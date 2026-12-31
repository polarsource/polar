# Polar Formal Specifications (TLA+)

Executable TLA+ specifications verified with the TLC model checker and coupled to the Python implementation via trace validation.

Each modeled subsystem lives in its own folder under `server/specs/<name>/` with:
- Passing baseline `.cfg` files (checked in CI via `just specs`)
- A `trace/` refinement validator (with an executable `trace/run.sh` entrypoint, enforced by `just specs-trace`) checked against Postgres (with fakeredis) execution traces
- Optional `scenarios/` configs documenting known assumption boundaries (verified as expected failures in CI via `./specs/run.sh --expect-fail`)

## Index

| Spec | Subsystem | Baseline Result | Properties Proved |
|---|---|---|---|
| [`reducer_billing/ReducerBilling.tla`](reducer_billing/ReducerBilling.tla) | Reducer bucketing, sealing, sync & metered billing | **PASS** (4 baseline configs) | `SlotPartition`, `ConsistentGenerations`, `NoDoubleBilling`, `SlotUsageConservation`, `NoPhantomUsage`, `Immutability` |

---

## `reducer_billing/ReducerBilling.tla`

Models a single customer and usage reducer across all three `AggregationMode`s in `polar/reducer/strategies.py` (`numeric` = `Count`/`Sum`/`Avg`/`Min`/`Max`, `unique` = `Unique`, `last` = `Last`):

| TLA+ Action | Polar Implementation |
|---|---|
| `IngestEvent` / `StartIngest` + `CommitIngest` | `event/service.py` (`insert_staged_batch` + `rollup`), `reducer/buckets.py` (`add_to_closed_buckets`), `reducer/bucket_repository.py` (`advance_events_ingested_at`) |
| `SyncSlot` | `reducer/service.py` (`sync_bucket`), `reducer/buckets.py` (`sync_bucket_intervals`) |
| `SealBuckets` | `reducer/buckets.py` (`split_interval`, `seal_buckets`), `reducer/bucket_repository.py` (`get_unsynced_for_seal`, `mark_as_sealed`) |
| `StartOrder` | `billing_interval/service.py` (`seal_usage`), `reducer/service.py` (`seal_usage`), `reducer/bucket_repository.py` (`get_unbilled_totals`) |
| `FinalizeOrder` | `billing_entry/service.py` (`_create_order_items_from_reducers`), `reducer/service.py` (`mark_as_billed`) |

### Verified Baselines vs. Known Assumption Boundaries

| Config | Result | What It Proves / Documents |
|---|---|---|
| [`reducer_billing/ReducerBilling.cfg`](reducer_billing/ReducerBilling.cfg) | **PASS** (630,668 states / 214,334 distinct) | All safety and immutability properties hold exhaustively — including active-slot sealing (`AllowActiveSlotSeal = TRUE`) — when ingest+rollup is atomic with ordered clocks and `paid_on_creation = FALSE`. |
| [`reducer_billing/ReducerBillingClosedSlot.cfg`](reducer_billing/ReducerBillingClosedSlot.cfg) | **PASS** (1,367,300 states / 336,346 distinct) | Closed-slot sealing (`numeric` mode) under **both** equal wall-clock timestamps (`StrictWallClock = FALSE`) **and** non-atomic MVCC ingest/seal interleaving (`AllowNonAtomicIngest = TRUE`). |
| [`reducer_billing/ReducerBillingClosedSlotUnique.cfg`](reducer_billing/ReducerBillingClosedSlotUnique.cfg) | **PASS** (5,326,563 states / 1,306,460 distinct) | Same closed-slot MVCC + timestamp-tie model for `unique` aggregation with `Values = {1, 2}`. |
| [`reducer_billing/ReducerBillingClosedSlotLast.cfg`](reducer_billing/ReducerBillingClosedSlotLast.cfg) | **PASS** (5,327,079 states / 1,306,532 distinct) | Same closed-slot MVCC + timestamp-tie model for `last` aggregation with `Values = {1, 2}`, exercising `#18499`'s higher-value tie-break on equal event timestamps. |
| [`reducer_billing/scenarios/PaidOnCreation.cfg`](reducer_billing/scenarios/PaidOnCreation.cfg) | **EXPECTED FAIL** (`NoDoubleBilling`, 8 steps) | Two concurrent orders snapshot the same sealed bucket; the second has `paid_on_creation = TRUE` and cannot roll back when `mark_as_billed` returns a partial count. Verified in CI with `--expect-fail` to ensure `Safety` cannot be accidentally weakened. |

---

## Running TLC

From `server/`:

```bash
just specs                                                      # run all passing baselines
./specs/run.sh --expect-fail reducer_billing/scenarios/PaidOnCreation.cfg
```

`run.sh` downloads and SHA256-verifies `tla2tools.jar` (`v1.8.0`) once into `/tmp`, and uses local Java if installed or falls back to Docker (`eclipse-temurin:21-jre-alpine`).

## Trace Validation (Code ↔ Spec Refinement)

To verify that Polar's Postgres implementation (with fakeredis) refines `ReducerBilling.tla`:

```bash
just specs-trace
```

This runs the stateful Hypothesis suite (`tests/reducer/test_state_machine.py`) across `numeric`, `unique`, and `last` modes, asserts that every atomic spec action (`Tick`, `IngestEvent`, `SyncSlot`, `SealBuckets`, `StartOrder`, `FinalizeOrder`) was exercised against Postgres, records every observed state sequence, and validates all traces under TLC (`reducer_billing/trace/TraceReducerBilling.tla`) to confirm every real transition is permitted by `ReducerBilling!Next` and satisfies `Init`, `Safety`, and `Immutability`. Non-atomic MVCC ingest interleavings (`StartIngest`/`CommitIngest`) are explored exhaustively by TLC in the `ReducerBillingClosedSlot*` baselines.

### When `Specs / trace-validation` fails on a PR

A trace validation failure means a real Postgres transition diverged from `ReducerBilling.tla` (TLC prints the exact `traceNum` and `traceIdx`):
- If the behavior change was **unintended**, you found a bug in the implementation.
- If the behavior change was **intentional**, update `ReducerBilling.tla` (and `tests/reducer/test_state_machine.py` if the state projection changed) and re-run `just specs && just specs-trace` to prove the new behavior preserves all invariants.
