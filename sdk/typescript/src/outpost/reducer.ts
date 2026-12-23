import { createHash } from "node:crypto";

import { getPropertyReader, type Event, type PropertyReader } from "./event";

export interface FilterClause {
  property: string;
  operator: "eq" | "ne" | "gt" | "gte" | "lt" | "lte" | "like" | "not_like";
  value: string | number | boolean;
}
export interface Filter {
  conjunction: "and" | "or";
  clauses: (Filter | FilterClause)[];
}
export type Aggregation =
  | { func: "count" }
  | { func: "sum" | "min" | "max" | "avg" | "unique" | "last"; property: string };
// The meter versions sharing an external ID each have their own reducers: one only is current.
export interface ReducerMeter {
  id: string;
  external_id: string | null;
  is_current: boolean;
}
export interface Reducer {
  id: string;
  kind: "usage" | "credit";
  filter: Filter;
  aggregation: Aggregation;
  meters?: ReducerMeter[];
}
const REDUCIBLE: ReadonlySet<string> = new Set([
  "count",
  "sum",
  "min",
  "max",
  "avg",
  "unique",
  "last",
]);
// Polar aggregates in ways Outpost does not reduce: those meters are unknown to it.
export const isReducible = (reducer: Reducer): boolean => REDUCIBLE.has(reducer.aggregation.func);
// A number's shortest digits without an exponent: Python spells it the same way.
const plainDecimal = (value: number): string => {
  const [mantissa, exponent = "0"] = Math.abs(value).toString().split("e");
  const [whole, fraction = ""] = mantissa.split(".");
  const digits = whole + fraction;
  const point = whole.length + Number(exponent);
  let text =
    point <= 0
      ? `0.${"0".repeat(-point)}${digits}`
      : point >= digits.length
        ? digits + "0".repeat(point - digits.length)
        : `${digits.slice(0, point)}.${digits.slice(point)}`;
  text = text.replace(/^0+(?=\d)/, "");
  if (text.includes(".")) text = text.replace(/\.?0+$/, "");
  return value < 0 ? `-${text}` : text;
};
// A unique meter's value as Polar hashes it: a type prefix, then SHA-256 cut to 16 bytes.
export const hashUniqueValue = (value: unknown): Buffer | null => {
  let canonical: string;
  if (typeof value === "boolean") canonical = `b:${value}`;
  else if (typeof value === "string") canonical = `s:${value}`;
  else if (typeof value === "number" && Number.isFinite(value))
    canonical = value === 0 ? "n:0" : `n:${plainDecimal(value)}`;
  else return null;
  return createHash("sha256").update(canonical).digest().subarray(0, 16);
};
// The latest event of a last reducer: its timestamp, in microseconds, and its value.
export interface LastValue {
  at: number;
  value: number;
}
export interface BucketStatistics {
  count: number;
  sum: number;
  min: number | null;
  max: number | null;
  last?: LastValue;
}
export const lastEntry = ({ at, value }: LastValue): string => `l:${at}:${value}`;
// On a tie the greatest value counts, as on Polar: no order of the events decides it.
const isAfter = (a: LastValue, b: LastValue): boolean =>
  a.at > b.at || (a.at === b.at && a.value > b.value);
export const emptyStatistics = (): BucketStatistics => ({ count: 0, sum: 0, min: null, max: null });
export const addStatistics = (target: BucketStatistics, other: BucketStatistics): void => {
  const total = target.sum + other.sum;
  if (!Number.isFinite(total)) throw new TypeError("Aggregation values must be finite");
  target.count += other.count;
  target.sum = total;
  if (other.min !== null)
    target.min = target.min === null ? other.min : Math.min(target.min, other.min);
  if (other.max !== null)
    target.max = target.max === null ? other.max : Math.max(target.max, other.max);
  if (other.last && (!target.last || isAfter(other.last, target.last))) target.last = other.last;
};
export const quantity = (
  statistics: BucketStatistics,
  func: Exclude<Aggregation["func"], "unique">,
): number => {
  switch (func) {
    case "count":
      return statistics.count;
    case "sum":
      return statistics.sum;
    case "min":
      return statistics.min ?? 0;
    case "max":
      return statistics.max ?? 0;
    case "avg":
      return statistics.count ? statistics.sum / statistics.count : 0;
    case "last":
      return statistics.last?.value ?? 0;
  }
};
// Polar's snapshot holds a unique reducer's values as their 16-byte hashes, in one base64 string.
export const uniqueValues = (hashes?: string | null): string[] => {
  const bytes = Buffer.from(hashes ?? "", "base64");
  const values: string[] = [];
  for (let offset = 0; offset < bytes.length; offset += 16)
    values.push(`u:${bytes.subarray(offset, offset + 16).toString("hex")}`);
  return values;
};
export interface EventMatch {
  reducer: string;
  // A unique reducer's value is `u:` and its hash in hex, a last reducer's is `l:`, the event's
  // timestamp and its value.
  value: number | string | null;
}
export const BUCKET_SIZE = 300000000;

export const getBucketStart = (timestamp: number): number => {
  if (!Number.isSafeInteger(timestamp)) throw new TypeError("Invalid bucket timestamp");
  return Math.floor(timestamp / BUCKET_SIZE) * BUCKET_SIZE;
};

export type EventMatcher = (event: Event) => boolean;
export type ReducerMatchers = readonly (readonly [Reducer, EventMatcher, PropertyReader])[];

export const getMatcher = (filter: Filter | FilterClause): EventMatcher => {
  if (!("property" in filter)) {
    const children = filter.clauses.map(getMatcher);
    if (children.length === 0) return () => true;
    if (children.length === 1) return children[0];
    return filter.conjunction === "and"
      ? (event) => children.every((match) => match(event))
      : (event) => children.some((match) => match(event));
  }
  const read = getPropertyReader(filter.property);
  if (filter.operator === "eq" || filter.operator === "ne") {
    // Like Polar, values of different types are never equal: `true` is not 1.
    const expected = filter.value;
    const equal = filter.operator === "eq";
    return (event) => {
      const actual = read(event);
      if (actual === undefined || actual === null) return false;
      return (actual === expected) === equal;
    };
  }
  if (filter.operator === "like" || filter.operator === "not_like") {
    // Polar compares strings; a number or boolean on either side matches nothing.
    const expected = filter.value;
    if (typeof expected !== "string") return () => false;
    const contains = filter.operator === "like";
    return (event) => {
      const actual = read(event);
      return typeof actual === "string" && actual.includes(expected) === contains;
    };
  }
  const expected = filter.value;
  if (typeof expected !== "number" && typeof expected !== "string") return () => false;
  const type = typeof expected;
  switch (filter.operator) {
    case "gt":
      return (event) => {
        const actual = read(event);
        return typeof actual === type && (actual as number | string) > expected;
      };
    case "gte":
      return (event) => {
        const actual = read(event);
        return typeof actual === type && (actual as number | string) >= expected;
      };
    case "lt":
      return (event) => {
        const actual = read(event);
        return typeof actual === type && (actual as number | string) < expected;
      };
    case "lte":
      return (event) => {
        const actual = read(event);
        return typeof actual === type && (actual as number | string) <= expected;
      };
  }
};

// Credit reducers count Polar's system events: no local event matches them.
export const withMatchers = (reducers: readonly Reducer[]): ReducerMatchers =>
  reducers
    .filter((reducer) => reducer.kind === "usage")
    .map(
      (reducer) =>
        [
          reducer,
          getMatcher(reducer.filter),
          reducer.aggregation.func === "count"
            ? () => 1
            : getPropertyReader(reducer.aggregation.property),
        ] as const,
    );

// The reducers an event counts for, each with the event's value, or null when it only counts.
export const matchEvent = (matchers: ReducerMatchers, event: Event): EventMatch[] => {
  const matches: EventMatch[] = [];
  for (const [reducer, match, read] of matchers) {
    if (!match(event)) continue;
    const value = read(event);
    if (reducer.aggregation.func === "unique") {
      const hash = hashUniqueValue(value);
      if (hash) matches.push({ reducer: reducer.id, value: `u:${hash.toString("hex")}` });
      continue;
    }
    if (typeof value !== "number") continue;
    if (!Number.isFinite(value)) throw new TypeError("Aggregation values must be finite");
    const { func } = reducer.aggregation;
    matches.push({
      reducer: reducer.id,
      value:
        func === "count"
          ? null
          : func === "last"
            ? lastEntry({ at: event.timestamp, value })
            : value,
    });
  }
  return matches;
};
