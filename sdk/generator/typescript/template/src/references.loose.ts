// Type-checked with `strictNullChecks` off by `tsconfig.loose.json`, as callers
// without strict mode compile it, against the built types. Never run.
import { createPolar, type ExternalId } from "@polar-sh/sdk/{{ ir.versions[-1].version }}";

const withoutConfig = createPolar({ accessToken: "token" });

export const withoutConfigCalls = async () => {
  await withoutConfig.checkouts.create({
    external_products: ["pro"],
    custom_field_data: { terms: true, company: "Acme" },
  });
  await withoutConfig.subscriptions.create({
    external_customer_id: "alice",
    external_product_id: "pro",
  });
  await withoutConfig.subscriptions.list({ external_product_id: ["pro", "legacy"] });
  await withoutConfig.customerMeters.list({ external_meter_id: "calls" });
  await withoutConfig.actor({ external_customer_id: "alice" }).track({ name: "anything" });
  await withoutConfig.actor({ external_customer_id: "alice" }).meter({ external_meter_id: "any" });
  await withoutConfig.events.ingest({ events: [{ name: "anything", external_customer_id: "alice" }] });
};

const config = {} as {
  readonly "~catalogReferences"?: {
    readonly events: { readonly tool_call: { readonly metadata: { tool: string } } };
    readonly products: {
      readonly pro: true;
      readonly topup: true;
    };
    readonly benefits: Record<never, never>;
    readonly meters: { readonly calls: true };
    readonly customFields: { readonly terms: { readonly type: "checkbox" } };
  };
};

const withConfig = createPolar({ accessToken: "token", config });

export const withConfigCalls = async () => {
  await withConfig.checkouts.create({ external_products: ["pro", "topup"] });
  await withConfig.checkouts.create({
    // @ts-expect-error not a product in the config
    external_products: ["prp"],
  });
  await withConfig.subscriptions.create({
    external_customer_id: "alice",
    // @ts-expect-error not a product in the config
    external_product_id: "prp",
  });
  await withConfig.checkouts.create({
    external_products: ["pro"],
    // @ts-expect-error terms is a checkbox
    custom_field_data: { terms: "yes" },
  });
  await withConfig.actor({ external_customer_id: "alice" }).track({
    // @ts-expect-error not an event in the config
    name: "signup",
  });
  await withConfig.events.ingest({
    events: [{ name: "tool_call", external_customer_id: "alice", metadata: { tool: "search" } }],
  });
  await withConfig.events.ingest({
    events: [
      {
        // @ts-expect-error not an event in the config
        name: "signup",
        external_customer_id: "alice",
      },
    ],
  });
  await withConfig.meter({
    external_customer_id: "alice",
    // @ts-expect-error not a meter in the config
    external_meter_id: "requests",
  });
};

export const product: ExternalId<typeof config, "products"> = "pro";
// @ts-expect-error not a product in the config
export const undeclaredProduct: ExternalId<typeof config, "products"> = "prp";
