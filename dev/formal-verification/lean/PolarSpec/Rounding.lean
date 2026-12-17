/-!
# Rounding

Exact models of the two roundings Polar uses on non-negative rationals `n / d`:

* `roundHalfUp`  — `polar.kit.math.polar_round` (ties away from zero).
* `roundHalfEven` — Python's built-in `round()` on a `Decimal` (ties to even).
-/

namespace PolarSpec

def roundHalfUp (n d : Nat) : Nat :=
  if 2 * (n % d) ≥ d then n / d + 1 else n / d

def roundHalfEven (n d : Nat) : Nat :=
  if 2 * (n % d) < d then n / d
  else if 2 * (n % d) > d then n / d + 1
  else if (n / d) % 2 = 0 then n / d
  else n / d + 1

private theorem div_le_of_le_mul' {n m d : Nat} (h : n ≤ m * d) : n / d ≤ m := by
  rcases Nat.eq_zero_or_pos d with rfl | hd
  · simp
  · exact (Nat.div_le_iff_le_mul_add_pred hd).2 (by rw [Nat.mul_comm d m]; omega)

/-- If the quotient reaches `m`, the division was exact. -/
private theorem mod_eq_zero_of_div_eq {n m d : Nat} (h : n ≤ m * d) (hq : n / d = m) :
    n % d = 0 := by
  have := Nat.div_add_mod n d
  rw [hq] at this
  have : d * m = m * d := Nat.mul_comm d m
  omega

/-- Rounding `n / d` to the nearest integer never exceeds an upper bound `m ≥ n / d`. -/
theorem roundHalfUp_le {n m d : Nat} (hd : 0 < d) (h : n ≤ m * d) :
    roundHalfUp n d ≤ m := by
  have hq := div_le_of_le_mul' h
  unfold roundHalfUp
  split
  · rcases Nat.lt_or_eq_of_le hq with hlt | heq
    · omega
    · have := mod_eq_zero_of_div_eq h heq
      omega
  · exact hq

theorem roundHalfEven_le {n m d : Nat} (hd : 0 < d) (h : n ≤ m * d) :
    roundHalfEven n d ≤ m := by
  have hq := div_le_of_le_mul' h
  unfold roundHalfEven
  repeat' split
  all_goals
    first
    | exact hq
    | rcases Nat.lt_or_eq_of_le hq with hlt | heq
      · omega
      · have := mod_eq_zero_of_div_eq h heq
        omega

theorem roundHalfUp_exact (m d : Nat) (hd : 0 < d) : roundHalfUp (m * d) d = m := by
  unfold roundHalfUp
  rw [Nat.mul_mod_left, Nat.mul_div_cancel _ hd]
  split <;> omega

theorem roundHalfEven_exact (m d : Nat) (hd : 0 < d) : roundHalfEven (m * d) d = m := by
  unfold roundHalfEven
  rw [Nat.mul_mod_left, Nat.mul_div_cancel _ hd]
  repeat' split
  all_goals omega

theorem roundHalfEven_zero (d : Nat) : roundHalfEven 0 d = 0 := by
  unfold roundHalfEven
  simp

end PolarSpec
