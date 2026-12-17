# Formal verification demo

Three complementary techniques applied to Polar's money logic, from cheapest to
strongest guarantee. Run everything with `./run.sh` (needs `lake`, `uv` and `java`).

| | Technique | Target | What it gives you |
|---|---|---|---|
| 1 | **Hypothesis** (property-based tests) | the real Python code | a rule checked on hundreds of generated inputs per run |
| 2 | **Lean** (proofs + differential testing) | a model of the code, linked to the code by an oracle | a rule proved for *every* input of the model |
| 3 | **TLA+** (model checking) | the renewal protocol: scheduler, broker, workers | every interleaving of a bounded system explored |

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

## Findings

Both are documented as strict `xfail` tests, so the suite stays green and fails if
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

## Limits

- The Lean models are hand-written mirrors of the Python code. They can drift, and
  the differential tests are what catch that drift.
- TLC checks bounded instances (2–3 workers, a few periods), not every size.
- None of this covers Stripe, webhooks, the database schema or permissions.
