# Formal verification demo

Three complementary techniques applied to Polar's money logic, from cheapest to
strongest guarantee. Run everything with `./run.sh` (needs `lake`, `uv` and `java`).

| | Technique | Target | What it gives you |
|---|---|---|---|
| 1 | **Hypothesis** (property-based tests) | the real Python code | a rule checked on hundreds of generated inputs per run |
| 2 | **Lean** (proofs + differential testing) | a model of the code, linked to the code by an oracle | a rule proved for *every* input of the model |
| 3 | **TLA+** (model checking) | protocols: renewal, usage billing, catalog migration | every interleaving of a bounded system explored |

## 1. Hypothesis: `hypothesis/test_properties.py`

Properties of the real functions:

- `calculate_time_proration` is a fraction in `[0, 1]` inside a period.
- A percentage discount (≤ 100%) never exceeds the amount.
- `DiscountFixed.allocate_discount_amounts` keeps the length, sums to
  `min(fixed, total)` and never gives a line more than its amount.

## 2. Lean: `lean/PolarSpec/`

Exact models of the same functions, with machine-checked theorems (no `sorry`):

| Theorem | Statement |
|---|---|
| `roundHalfUp_le`, `roundHalfEven_le` | rounding `n/d` never exceeds an upper bound `m ≥ n/d` |
| `percentDiscount_le`, `percentDiscount_full` | `polar_round(amount·bp/10⁴) ≤ amount` for `bp ≤ 10⁴`, and `= amount` at 100% |
| `fixedDiscount_le` | a fixed discount is capped at the amount |
| `prorate_le`, `prorate_full`, `prorate_none` | a proration is at most the full net amount, equal to it at the start of the period, `0` at the end |
| `allocate_sum` | the largest-remainder allocation sums to exactly `min(fixed, Σ amounts)` for every input, ties included |
| `allocate_length` | one share per line |

A proof only covers the model. `lean/Oracle.lean` compiles the model into an
executable, and `hypothesis/test_differential.py` checks that the Python code gives
the same answers as the proven model on generated inputs. Percentage discounts and
fixed allocations match exactly, so the theorems apply to the production code on
every input that was tested.

"Each share ≤ its line" is **not** proved in Lean: the proof needs sorting lemmas.
It is covered by Hypothesis instead.

## 3. TLA+: `tla/SubscriptionCycle.tla`

A model of one subscription's renewal. The scheduler claims it with a conditional
`UPDATE … WHERE scheduler_locked_at IS NULL`, Dramatiq delivers at least once (crashes,
and time limits where the message comes back while the first worker keeps running),
and the worker uses `SELECT … FOR UPDATE` plus a `current_period_end <= now` check.

Invariants: no period billed twice, no period billed before it starts, one renewal per
period advance.

| Config | Guards | Result |
|---|---|---|
| `real.cfg` | FOR UPDATE + due check | ✅ no error (659 states) |
| `real_large.cfg` | same, 3 workers, 5 periods, 4 redeliveries | ✅ no error (19,072 states) |
| `no_due_check.cfg` | FOR UPDATE only | ❌ `NoChargeAhead`: worker commits, crashes before ack, the redelivered message bills the next period early |
| `no_for_update.cfg` | due check only | ❌ `NoDoubleCharge`: a time-limited worker and its redelivered copy both read the same `current_period_end` and both bill it |

Both guards in `subscription_cycle` are load-bearing. The scheduler lock alone does
not stop double billing, because of at-least-once redelivery. A manual
`subscription_cycle(force=True)` run skips the due check, so it behaves like
`no_due_check`: send it at most once.

## 4. Usage-based billing, proration of credits, catalog migrations

### Hypothesis: `hypothesis/test_usage.py`

Against the real code (`polar/product/tiers.py`, `MeteredPrice.get_amount_and_label`,
`BillingEntryService._price_reducer_charge`, meter credit `_prorate`):

- Graduated tiers: more usage never costs less.
- Metered prices: the charge is never negative and never above `cap_amount`.
- Unit and graduated prices: more credits never raise the charge.
- A mid-period switch to a price version with the same rate splits usage into lines;
  the customer pays what one line would cost, within one cent per extra line.
- Credits never raise a charge spread over several prices (credits consumed oldest first).
- Prorated meter credits on a plan change never exceed the full grant, and are within
  one unit of the exact value.
- Differential: `Tiers.calculate` (volume and graduated) and the metered charge with
  credits and cap match the Lean model exactly.

### Lean: `lean/PolarSpec/Tiers.lean`

| Theorem | Statement |
|---|---|
| `graduated_mono` | graduated pricing: more usage never costs less |
| `graduated_charges_every_unit` | with an unbounded tier, every unit pays at least the lowest rate |
| `graduated_bounded_last_tier_is_free` | without one, usage past the last bound is free. The API and declarative-config schemas require an unbounded last tier for metered prices; `Tiers.calculate` itself does not check |
| `roundHalfUp_mono` | `polar_round` is monotone |
| `meteredCharge_le_cap` | the charge never exceeds the cap |
| `meteredCharge_credits_antitone`, `graduated_credits_antitone` | for any monotone price, more credits never raise the charge, cap or not |
| `volume_more_usage_can_cost_less` | volume pricing: 11 units can cost less than 10 |
| `volume_credit_can_raise_charge` | so on a volume price, a credit can raise the charge |
| `prorateCredits_le` | prorated meter credits never exceed the grant |

### TLA+: `tla/UsageBilling.tla`

`seal_usage` reads the customer's unbilled buckets, a sync (`paid_on_creation`) order
charges the card, then `mark_as_billed` marks only buckets still unbilled and compares
the count. On a conflict, a background order rolls back and retries, while a sync order
only logs.

| Config | Result |
|---|---|
| `usage_same_subscription` (orders serialized by the subscription row lock, one sync) | ✅ no error |
| `usage_shared_meter_background` (two unserialized orders read the same buckets, both background) | ✅ no error: the count check rolls back the loser |
| `usage_shared_meter_sync` (same, one sync) | ❌ `NoDoubleBilling`: the sync order pays for buckets the other order marks first |
| `usage_no_rowcount_check` (count check removed) | ❌ `NoDoubleBilling` |
| `usage_owned_windows_sync` (each bucket's time owned by one subscription, one sync) | ✅ no error |
| `usage_owned_windows_no_check` (same, count check removed) | ✅ no error: ownership alone prevents it |

**Is the failing case reachable in production? No, as far as the code shows.**

- Two orders on one subscription are serialized by the subscription row lock and the
  `billing_entry.pending` advisory lock.
- Two subscriptions of one customer can bill the same meter when the organization
  enables `allow_multiple_subscriptions`. But `resolve_ownership` gives each slice of
  time to the earliest started subscription covering it, and an order seals only its own
  subscription's windows (`select_settlement_windows`). The two orders read disjoint
  usage buckets, which is `usage_owned_windows_*`. Ownership is covered by
  `tests/billing_interval/test_service.py::test_earliest_subscription_owns_overlapping_usage`.
- The only sync order that seals usage is ending a trial now (`cycle_sync`). Usage
  before its cutoff falls in the trial interval (`UsagePolicy.trial`), which is never
  charged, so it creates no metered items and marks no buckets.

So the count check and its log are defense in depth today. They become load-bearing
if a change ever lets two orders read the same usage buckets: overlapping ownership,
or a sync order that bills charged usage.

Not covered by this argument: the credit buckets that `seal_usage` settles are per
customer and meter, not per subscription. Two concurrent orders of two subscriptions
sharing a meter could read the same credits. A background order rolls back, so only a
sync order with metered items could apply them twice (an undercharge, not a double
charge), and no sync order has metered items today. When a meter reset exists, the
seal's advisory lock on the bucket at the reset serializes them anyway.

### TLA+: `tla/CatalogMigration.tla`

Batches of `SELECT … FOR UPDATE` in id order after a cursor, scheduling a switch at
the next renewal for movable subscriptions (archived version, not canceling, no pending
change), while customers cancel, un-cancel and schedule changes, and renewals apply
pending changes.

| Config | Result |
|---|---|
| `migration_real` | ✅ a customer's scheduled change is never replaced, and every subscription that stayed movable is switching once the migration is done (98,355 states) |
| `migration_no_for_update` | ❌ the batch reads a row, the customer schedules a change, the batch overwrites it |
| `migration_leaves_no_one` | ❌ by design: a subscription canceling at the start is skipped; if the customer un-cancels after the migration, it stays on the archived version until another migration runs |

## Findings

All are documented as strict `xfail` tests, so the suite stays green and fails if
the behavior changes.

1. **`calculate_time_proration` breaks its contract outside the period.** The
   docstring promises a value between 0 and 1. Hypothesis shrank to
   `start=1, end=2, now=0` → `2`, and `start == end` → division by zero. Today
   the callers pass `now` within the period, but the precondition is implicit.
2. **Proration double-rounds.** The proration factor `remaining/total` is a 28-digit
   `Decimal`, so exact `.5` ties round either way: `net=3, remaining=1, total=6`
   (exactly 0.5) gives `1` where round-half-even gives `0`, and `12180, 1, 280`
   (43.5) gives `43` instead of `44`. It is always within one cent of the exact
   value (`test_proration_within_one_cent_of_lean`). Random inputs never found it:
   the tie-focused strategy, designed from the Lean spec, finds it at once.
3. **On a metered volume price, credits can raise the charge.** Tiers ≤ 10 units at
   $1, then $0.50: 11 units cost $5.50, but 11 units with 1 credited unit are billed
   as 10 units, $10. Volume pricing is not monotone (by design), and credits are
   subtracted before pricing, so they inherit that. Random search rarely lands on it;
   the counterexample comes from the Lean theorem. Whether to cap the credited charge
   at the uncredited one is a product decision.
4. *(Checked, not reachable.)* The `usage_shared_meter_sync` double charge needs two
   orders reading the same usage buckets with one paid on creation. Window ownership
   and the trial usage policy rule that out today; see the usage billing section.
5. **A catalog migration does not catch subscriptions that become movable later**
   (un-canceled, or a pending change dropped) after the cursor passed them. Probably
   intended, since the outdated list shows them, but worth confirming.

A note that is not a finding: `_price_reducer_charge` passes units through `float`
before `Decimal(str(units))`, which drops digits past about 16 significant figures.
That does not change a cent at realistic volumes.

## Limits

- The Lean models are hand-written mirrors of the Python code. They can drift, and
  the differential tests are what catch that drift.
- TLC checks bounded instances (2–3 workers or orders, a few periods, buckets or
  subscriptions), not every size.
- None of this covers Stripe, webhooks, the database schema or permissions.
