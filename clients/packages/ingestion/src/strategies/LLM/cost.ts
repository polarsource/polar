import * as Option from 'effect/Option'
import * as Schema from 'effect/Schema'

const MAX_COST_CENTS = 100_000

// Polar rejects an event whose cost has more than 12 decimals or is too large.
// The decimal point moves in the text, so cents carry no float error from * 100
export const cents = (usd: number | string | undefined) => {
  const [mantissa, exponent = '0'] = String(Number(usd)).split('e')
  const amount = Number(
    Number(`${mantissa}e${Number(exponent) + 2}`).toFixed(12),
  )

  return amount > 0 && amount < MAX_COST_CENTS ? amount : undefined
}

const Amount = Schema.optional(Schema.NullOr(Schema.Finite))

// OpenRouter's usage accounting, in USD. Chat Completions splits the upstream
// cost into prompt and completions, the Responses API into input and output.
const OpenRouterUsage = Schema.Struct({
  cost: Amount,
  is_byok: Schema.optional(Schema.NullOr(Schema.Boolean)),
  cost_details: Schema.optional(
    Schema.NullOr(
      Schema.Struct({
        upstream_inference_cost: Amount,
        upstream_inference_prompt_cost: Amount,
        upstream_inference_completions_cost: Amount,
        upstream_inference_input_cost: Amount,
        upstream_inference_output_cost: Amount,
      }),
    ),
  ),
})

const decodeOpenRouterUsage = Schema.decodeUnknownOption(OpenRouterUsage)

const isAmount = (amount: number | null | undefined): amount is number =>
  amount != null && amount >= 0

const upstreamCost = (
  details: (typeof OpenRouterUsage.Type)['cost_details'],
) => {
  const total = details?.upstream_inference_cost

  if (total != null) {
    return isAmount(total) ? total : undefined
  }

  const input =
    details?.upstream_inference_prompt_cost ??
    details?.upstream_inference_input_cost
  const output =
    details?.upstream_inference_completions_cost ??
    details?.upstream_inference_output_cost

  return isAmount(input) && isAmount(output) ? input + output : undefined
}

// With the user's own provider key (BYOK), OpenRouter's cost is only its fee
// and the provider bills the model separately, as the upstream cost
const openRouterCost = (usage: typeof OpenRouterUsage.Type) => {
  if (!isAmount(usage.cost)) {
    return undefined
  }

  if (usage.is_byok !== true) {
    return cents(usage.cost)
  }

  const upstream = upstreamCost(usage.cost_details)

  return upstream === undefined ? undefined : cents(usage.cost + upstream)
}

// The cost OpenRouter, or a host with the same usage fields, reports in USD, converted to cents
export const reportedCost = (usage: unknown) =>
  Option.getOrUndefined(
    Option.map(decodeOpenRouterUsage(usage), openRouterCost),
  )
