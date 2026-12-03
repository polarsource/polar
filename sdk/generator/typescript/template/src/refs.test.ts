import { describe, expectTypeOf, it } from "vitest";
import { createPolar } from "./{{ ir.versions[-1].version }}";

// The shape `defineConfig` from `@polar-sh/config` carries under `~refs`.
const config = {} as {
  readonly "~refs"?: {
    readonly events: { readonly tool_call: { readonly metadata: { tool: string } } };
    readonly products: {
      readonly pro: { readonly billing: "recurring"; readonly deprecated: false };
      readonly legacy: { readonly billing: "recurring"; readonly deprecated: true };
      readonly topup: { readonly billing: "once"; readonly deprecated: false };
    };
    readonly benefits: { readonly api: { readonly deprecated: false } };
    readonly meters: { readonly calls: { readonly deprecated: false } };
    readonly customFields: {
      readonly company: { readonly type: "text" };
      readonly terms: { readonly type: "checkbox" };
    };
  };
};

type Body<Method extends (...args: never[]) => unknown> = NonNullable<Parameters<Method>[0]>;

describe("a client with a config", () => {
  const polar = createPolar({ accessToken: "token", config });

  it("sells only active products", () => {
    type Checkout = Extract<Body<typeof polar.checkouts.create>, { external_products: unknown }>;
    expectTypeOf<Checkout["external_products"][number]>().toEqualTypeOf<"pro" | "topup">();
    expectTypeOf<keyof NonNullable<Checkout["prices"]>>().toEqualTypeOf<"pro" | "topup">();
  });

  it("subscribes only to active recurring products", () => {
    type Subscription = Extract<
      Body<typeof polar.subscriptions.create>,
      { external_product_id: unknown }
    >;
    expectTypeOf<Subscription["external_product_id"]>().toEqualTypeOf<"pro">();
  });

  it("filters by any product the config declares", () => {
    expectTypeOf<
      NonNullable<Body<typeof polar.subscriptions.list>["external_product_id"]>
    >().toEqualTypeOf<"pro" | "legacy" | "topup" | ("pro" | "legacy" | "topup")[]>();
  });

  it("tracks only declared events, with their metadata", () => {
    type Tracked = Parameters<ReturnType<typeof polar.actor>["track"]>[0];
    expectTypeOf<{ name: "tool_call"; metadata: { tool: "search" } }>().toExtend<Tracked>();
    expectTypeOf<{ name: "tool_call" }>().not.toExtend<Tracked>();
    expectTypeOf<{ name: "signup" }>().not.toExtend<Tracked>();
    expectTypeOf<{
      name: "tool_call";
      metadata: { tool: "search" };
      external_customer_id: "alice";
    }>().toExtend<Parameters<typeof polar.track>[0]>();
  });

  it("types custom field answers by the field's type", () => {
    type Answers = NonNullable<Body<typeof polar.checkouts.create>["custom_field_data"]>;
    expectTypeOf<Answers>().toEqualTypeOf<{
      company?: string | null;
      terms?: boolean | null;
    }>();
  });
});

describe("a client without a config", () => {
  const polar = createPolar({ accessToken: "token" });

  it("tracks any event", () => {
    type Tracked = Parameters<ReturnType<typeof polar.actor>["track"]>[0];
    expectTypeOf<{ name: "signup" }>().toExtend<Tracked>();
  });

  it("accepts any external ID", () => {
    type Checkout = Extract<Body<typeof polar.checkouts.create>, { external_products: unknown }>;
    expectTypeOf<Checkout["external_products"]>().toEqualTypeOf<string[]>();
    expectTypeOf<
      NonNullable<Body<typeof polar.checkouts.create>["custom_field_data"]>
    >().toEqualTypeOf<Record<string, string | number | boolean | null>>();
  });
});
