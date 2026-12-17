/-!
# Fixed-discount allocation

Model of `DiscountFixed.allocate_discount_amounts` (`polar/models/discount.py`):
the discount is split across line amounts proportionally, each share is floored,
and the units lost to flooring go to the lines with the largest remainders
(ties keep the original order, like Python's stable `sorted(..., reverse=True)`).

Main result, `allocate_sum`: the shares always add up to exactly
`min(fixed, sum(amounts))`, for every input.
-/

namespace PolarSpec

/-- Add one unit to every position whose index is in `bonus`. -/
def addBonus (bonus : List Nat) : Nat → List Nat → List Nat
  | _, [] => []
  | i, f :: fs => (f + if i ∈ bonus then 1 else 0) :: addBonus bonus (i + 1) fs

def allocate (fixed : Nat) (amounts : List Nat) : List Nat :=
  let total := amounts.sum
  if total = 0 then amounts.map (fun _ => 0) else
  let disc := min fixed total
  let floors := amounts.map (fun a => disc * a / total)
  let key := fun i => disc * amounts.getD i 0 % total
  let order := (List.range amounts.length).mergeSort (fun i j => key j ≤ key i)
  addBonus (order.take (disc - floors.sum)) 0 floors

/-! ## Arithmetic: flooring loses fewer units than there are lines -/

theorem floors_mods (c t : Nat) (l : List Nat) :
    (l.map (fun a => c * a / t)).sum * t + (l.map (fun a => c * a % t)).sum = c * l.sum := by
  induction l with
  | nil => simp
  | cons a l ih =>
    simp only [List.map_cons, List.sum_cons]
    have := Nat.div_add_mod (c * a) t
    rw [Nat.mul_add c a, Nat.add_mul]
    rw [Nat.mul_comm t] at this
    omega

theorem mods_lt (c t : Nat) (ht : 0 < t) (l : List Nat) (hl : l ≠ []) :
    (l.map (fun a => c * a % t)).sum < l.length * t := by
  induction l with
  | nil => contradiction
  | cons a l ih =>
    simp only [List.map_cons, List.sum_cons, List.length_cons, Nat.succ_mul]
    have := Nat.mod_lt (c * a) ht
    by_cases h : l = []
    · subst h; simp; omega
    · have := ih h; omega

theorem floors_le (c : Nat) (l : List Nat) (ht : 0 < l.sum) :
    (l.map (fun a => c * a / l.sum)).sum ≤ c := by
  have h := floors_mods c l.sum l
  apply Nat.le_of_mul_le_mul_right _ ht
  omega

/-- The units left over after flooring are fewer than the number of lines. -/
theorem leftover_lt (c : Nat) (l : List Nat) (ht : 0 < l.sum) :
    c - (l.map (fun a => c * a / l.sum)).sum < l.length := by
  have h := floors_mods c l.sum l
  have hl : l ≠ [] := by intro e; subst e; simp at ht
  have hr := mods_lt c l.sum ht l hl
  apply Nat.lt_of_mul_lt_mul_right (a := l.sum)
  rw [Nat.sub_mul, Nat.mul_comm c] at *
  omega

/-! ## Combinatorics: the bonus goes to `leftover` distinct lines -/

theorem addBonus_length (b : List Nat) (i : Nat) (l : List Nat) :
    (addBonus b i l).length = l.length := by
  induction l generalizing i with
  | nil => rfl
  | cons f l ih => simp [addBonus, ih]

theorem addBonus_sum (b : List Nat) (i : Nat) (l : List Nat) :
    (addBonus b i l).sum = l.sum + (List.range' i l.length).countP (· ∈ b) := by
  induction l generalizing i with
  | nil => simp [addBonus]
  | cons f l ih =>
    simp only [addBonus, List.sum_cons, ih, List.length_cons, List.range'_succ,
      List.countP_cons]
    split <;> simp_all <;> omega

theorem countP_mem_take (order : List Nat) (k : Nat) (hnd : order.Nodup)
    (hk : k ≤ order.length) :
    order.countP (· ∈ order.take k) = k := by
  conv => lhs; arg 2; rw [← List.take_append_drop k order]
  rw [List.countP_append]
  have h1 : (order.take k).countP (· ∈ order.take k) = k := by
    rw [List.countP_eq_length.mpr (by simp)]
    simp; omega
  have h2 : (order.drop k).countP (· ∈ order.take k) = 0 := by
    rw [List.countP_eq_zero]
    intro x hx hmem
    have := List.take_append_drop k order ▸ hnd
    exact (List.nodup_append.mp this).2.2 x (by simpa using hmem) x hx rfl
  omega

/-! ## Main theorem -/

/-- The allocated shares always add up to the discount on the combined total. -/
theorem allocate_sum (fixed : Nat) (amounts : List Nat) :
    (allocate fixed amounts).sum = min fixed amounts.sum := by
  unfold allocate
  dsimp only
  split
  · rename_i h
    rw [h, Nat.min_zero]
    clear h
    induction amounts with
    | nil => rfl
    | cons _ _ ih => simpa using ih
  · rename_i h
    have ht : 0 < amounts.sum := Nat.pos_of_ne_zero h
    generalize hd : min fixed amounts.sum = d
    have hperm := List.mergeSort_perm (List.range amounts.length)
      (fun i j => decide (d * amounts.getD j 0 % amounts.sum ≤ d * amounts.getD i 0 % amounts.sum))
    generalize (List.range amounts.length).mergeSort _ = order at hperm
    have hnd : order.Nodup := hperm.nodup_iff.mpr List.nodup_range
    have hlen : order.length = amounts.length := by simp [hperm.length_eq]
    have hle := floors_le d amounts ht
    have hlt := leftover_lt d amounts ht
    rw [addBonus_sum, List.length_map, ← List.range_eq_range', hperm.symm.countP_eq,
      countP_mem_take order _ hnd (by omega)]
    omega

theorem allocate_length (fixed : Nat) (amounts : List Nat) :
    (allocate fixed amounts).length = amounts.length := by
  unfold allocate
  dsimp only
  split
  · simp
  · simp [addBonus_length]

end PolarSpec
