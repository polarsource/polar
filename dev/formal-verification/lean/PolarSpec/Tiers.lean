import PolarSpec.Rounding

/-!
# Usage-based pricing

Models of `polar/product/tiers.py` (`Tiers.calculate`) and of
`MeteredPrice.get_amount_and_label` / `_apply_cap` in `polar/models/product_price.py`.

Rates are scaled integers: a rate of `r` means `r / scale` cents per unit (Polar stores
rates with 12 decimal places, so the oracle uses `scale = 10^12`). Quantities are whole
units here; fractional usage is covered by the Hypothesis tests.
-/

namespace PolarSpec

structure Tier where
  bound : Option Nat
  rate : Nat
deriving Repr, DecidableEq

/-- Graduated pricing: each tier charges its own rate for the units that fall in it.
`prev` is the previous tier's bound, `rem` the units still to place. -/
def graduated : List Tier → Nat → Nat → Nat
  | [], _, _ => 0
  | t :: ts, prev, rem =>
    match t.bound with
    | none => rem * t.rate
    | some b => min rem (b - prev) * t.rate + graduated ts b (rem - min rem (b - prev))

/-- Volume pricing: every unit is charged the rate of the tier the total falls in.
`none` when no tier covers the quantity (Python raises `InvalidQuantityError`). -/
def volume : List Tier → Nat → Option Nat
  | [], _ => none
  | t :: ts, q =>
    match t.bound with
    | none => some (t.rate * q)
    | some b => if q ≤ b then some (t.rate * q) else volume ts q

/-- `get_amount_and_label`: bill `units - credits` (never below zero), round half up to
cents, then cap. -/
def meteredCharge (price : Nat → Nat) (scale : Nat) (cap : Option Nat)
    (units credits : Nat) : Nat :=
  let amount := roundHalfUp (price (units - credits)) scale
  match cap with
  | none => amount
  | some c => min amount c

/-! ## Rounding is monotone -/

theorem roundHalfUp_eq (n d : Nat) (hd : 0 < d) : roundHalfUp n d = (2 * n + d) / (2 * d) := by
  have hdm := Nat.div_add_mod n d
  have hr := Nat.mod_lt n hd
  generalize n / d = q at *
  generalize n % d = r at *
  subst hdm
  unfold roundHalfUp
  rw [Nat.mul_add_mod_self_left, Nat.mod_eq_of_lt hr, Nat.mul_add_div hd, Nat.div_eq_of_lt hr]
  split
  · symm; apply Nat.div_eq_of_lt_le
    · rw [Nat.add_mul, Nat.mul_add 2 (d * q) r]; grind
    · rw [Nat.add_mul, Nat.mul_add 2 (d * q) r]; grind
  · symm; apply Nat.div_eq_of_lt_le
    · rw [Nat.add_mul, Nat.mul_add 2 (d * q) r]; grind
    · rw [Nat.add_mul, Nat.mul_add 2 (d * q) r]; grind

theorem roundHalfUp_mono {a b d : Nat} (hd : 0 < d) (h : a ≤ b) :
    roundHalfUp a d ≤ roundHalfUp b d := by
  rw [roundHalfUp_eq a d hd, roundHalfUp_eq b d hd]
  exact Nat.div_le_div_right (by omega)

/-! ## Graduated pricing -/

/-- More usage never costs less under graduated pricing. -/
theorem graduated_mono (ts : List Tier) (prev : Nat) {r₁ r₂ : Nat} (h : r₁ ≤ r₂) :
    graduated ts prev r₁ ≤ graduated ts prev r₂ := by
  induction ts generalizing prev r₁ r₂ with
  | nil => simp [graduated]
  | cons t ts ih =>
    unfold graduated
    split
    · exact Nat.mul_le_mul_right _ h
    · rename_i b _
      have h₁ : min r₁ (b - prev) ≤ min r₂ (b - prev) := by omega
      have h₂ : r₁ - min r₁ (b - prev) ≤ r₂ - min r₂ (b - prev) := by omega
      exact Nat.add_le_add (Nat.mul_le_mul_right _ h₁) (ih b h₂)

/-- With an unbounded tier, every unit is charged at least the lowest rate. -/
theorem graduated_charges_every_unit (ts : List Tier) (prev rem m : Nat)
    (hunb : ∃ t ∈ ts, t.bound = none) (hrate : ∀ t ∈ ts, m ≤ t.rate) :
    rem * m ≤ graduated ts prev rem := by
  induction ts generalizing prev rem with
  | nil => simp at hunb
  | cons t ts ih =>
    unfold graduated
    split
    · exact Nat.mul_le_mul_left _ (hrate t (by simp))
    · rename_i b hb
      have htail : ∃ t ∈ ts, t.bound = none := by
        obtain ⟨u, hu, hub⟩ := hunb
        rcases List.mem_cons.mp hu with rfl | hu
        · simp_all
        · exact ⟨u, hu, hub⟩
      have hrest := ih b (rem - min rem (b - prev)) htail (fun u hu => hrate u (by simp [hu]))
      have hhead := Nat.mul_le_mul_left (min rem (b - prev)) (hrate t (by simp))
      have : rem * m = min rem (b - prev) * m + (rem - min rem (b - prev)) * m := by
        rw [← Nat.add_mul]; congr 1; omega
      omega

/-- The precondition matters: without an unbounded last tier, usage past the last bound
is free. The API and declarative-config schemas reject such tiers for metered prices;
the engine itself does not check. -/
theorem graduated_bounded_last_tier_is_free :
    graduated [⟨some 10, 100⟩] 0 1000 = graduated [⟨some 10, 100⟩] 0 10 := by decide

/-! ## Credits and caps -/

theorem meteredCharge_le_cap (price : Nat → Nat) (scale cap units credits : Nat) :
    meteredCharge price scale (some cap) units credits ≤ cap :=
  Nat.min_le_right _ _

/-- For any monotone price (unit price, graduated tiers), more credits never raise
the charge, with or without a cap. -/
theorem meteredCharge_credits_antitone (price : Nat → Nat)
    (hmono : ∀ a b, a ≤ b → price a ≤ price b) (scale : Nat) (hs : 0 < scale)
    (cap : Option Nat) (units : Nat) {c₁ c₂ : Nat} (h : c₁ ≤ c₂) :
    meteredCharge price scale cap units c₂ ≤ meteredCharge price scale cap units c₁ := by
  have hp := roundHalfUp_mono hs (hmono _ _ (Nat.sub_le_sub_left h units))
  unfold meteredCharge
  cases cap with
  | none => exact hp
  | some c => dsimp only; omega

theorem graduated_credits_antitone (ts : List Tier) (scale : Nat) (hs : 0 < scale)
    (cap : Option Nat) (units : Nat) {c₁ c₂ : Nat} (h : c₁ ≤ c₂) :
    meteredCharge (graduated ts 0) scale cap units c₂
      ≤ meteredCharge (graduated ts 0) scale cap units c₁ :=
  meteredCharge_credits_antitone _ (fun _ _ => graduated_mono ts 0) scale hs cap units h

/-! ## Volume pricing is not monotone -/

def volumeTotal (ts : List Tier) (q : Nat) : Nat := (volume ts q).getD 0

/-- Volume pricing: one more unit can lower the bill (11 units cost less than 10). -/
theorem volume_more_usage_can_cost_less :
    volumeTotal [⟨some 10, 100⟩, ⟨none, 50⟩] 11 < volumeTotal [⟨some 10, 100⟩, ⟨none, 50⟩] 10 := by
  decide

/-- Consequence for metered volume prices: granting a credit can raise the charge.
11 units with 1 credited unit are billed as 10 units at the higher rate. -/
theorem volume_credit_can_raise_charge :
    meteredCharge (volumeTotal [⟨some 10, 100⟩, ⟨none, 50⟩]) 1 none 11 0
      < meteredCharge (volumeTotal [⟨some 10, 100⟩, ⟨none, 50⟩]) 1 none 11 1 := by
  decide

end PolarSpec
