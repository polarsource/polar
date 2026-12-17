import PolarSpec.Rounding

/-!
# Discounts and proration

Models of:

* `DiscountPercentage.get_discount_amount` — `polar_round(amount * bp / 10_000)`
* `DiscountFixed.get_discount_amount` — `min(fixed, amount)`
* The proration amount in `polar/subscription/update.py`:
  `round((base - discount) * remaining / total)`, specified here with the exact
  rational `remaining / total` (the Python code goes through a 28-digit `Decimal`).
-/

namespace PolarSpec

def percentDiscount (amount bp : Nat) : Nat :=
  roundHalfUp (amount * bp) 10000

def fixedDiscount (fixed amount : Nat) : Nat :=
  min fixed amount

/-- A percentage discount of at most 100% never exceeds the amount. -/
theorem percentDiscount_le (amount bp : Nat) (h : bp ≤ 10000) :
    percentDiscount amount bp ≤ amount :=
  roundHalfUp_le (by decide) (Nat.mul_le_mul_left amount h)

theorem percentDiscount_full (amount : Nat) : percentDiscount amount 10000 = amount :=
  roundHalfUp_exact amount 10000 (by decide)

theorem fixedDiscount_le (fixed amount : Nat) : fixedDiscount fixed amount ≤ amount :=
  Nat.min_le_right _ _

/-- Prorated amount for `remaining` out of `total` seconds of a period. -/
def prorate (net remaining total : Nat) : Nat :=
  if remaining = 0 then 0 else roundHalfEven (net * remaining) total

/-- A proration never charges or credits more than the full net amount. -/
theorem prorate_le (net remaining total : Nat) (ht : 0 < total) (h : remaining ≤ total) :
    prorate net remaining total ≤ net := by
  unfold prorate
  split
  · exact Nat.zero_le _
  · exact roundHalfEven_le ht (Nat.mul_le_mul_left net h)

/-- Changing plan at the very start of the period prorates the full amount. -/
theorem prorate_full (net total : Nat) (ht : 0 < total) : prorate net total total = net := by
  unfold prorate
  split
  · omega
  · exact roundHalfEven_exact net total ht

theorem prorate_none (net total : Nat) : prorate net 0 total = 0 := by
  simp [prorate]

/-- Meter credits granted for the rest of a cycle on a plan change (`_prorate` in
`polar/benefit/strategies/meter_credit/service.py`, rounding half up). -/
def prorateCredits (units remaining total : Nat) : Nat :=
  roundHalfUp (units * remaining) total

/-- A prorated credit grant never exceeds the full grant. -/
theorem prorateCredits_le (units remaining total : Nat) (ht : 0 < total)
    (h : remaining ≤ total) : prorateCredits units remaining total ≤ units :=
  roundHalfUp_le ht (Nat.mul_le_mul_left units h)

end PolarSpec
