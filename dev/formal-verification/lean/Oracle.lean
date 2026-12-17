import PolarSpec

/-!
Line-based oracle for differential testing. One query per line on stdin,
one answer per line on stdout:

    pct <amount> <basis_points>
    fixed <fixed> <amount>
    prorate <net> <remaining_seconds> <total_seconds>
    alloc <fixed> <amount_1> ... <amount_n>
    credits <units> <remaining_seconds> <total_seconds>
    tiers <volume|graduated> <quantity> <bound_1|inf> <rate_1> ...
    metered <volume|graduated> <cap|none> <units> <credits> <bound_1|inf> <rate_1> ...

Tier rates are scaled by 10^12 (Polar stores 12 decimal places). `tiers` answers in
scaled cents, `metered` in cents.
-/

open PolarSpec

def scale : Nat := 10 ^ 12

def parseTiers : List String → Option (List Tier)
  | [] => some []
  | b :: r :: rest => do
      let bound ← if b = "inf" then some none else (some <$> b.toNat?)
      pure (⟨bound, ← r.toNat?⟩ :: (← parseTiers rest))
  | _ => none

def tierPrice (kind : String) (ts : List Tier) : Option (Nat → Nat) :=
  match kind with
  | "graduated" => some (graduated ts 0)
  | "volume" => some (volumeTotal ts)
  | _ => none

def answer : List String → Option String
  | ["pct", a, bp] => do pure (toString (percentDiscount (← a.toNat?) (← bp.toNat?)))
  | ["fixed", f, a] => do pure (toString (fixedDiscount (← f.toNat?) (← a.toNat?)))
  | ["prorate", n, r, t] => do
      pure (toString (prorate (← n.toNat?) (← r.toNat?) (← t.toNat?)))
  | "alloc" :: f :: amounts => do
      let shares := allocate (← f.toNat?) (← amounts.mapM String.toNat?)
      pure (" ".intercalate (shares.map toString))
  | ["credits", u, r, t] => do
      pure (toString (prorateCredits (← u.toNat?) (← r.toNat?) (← t.toNat?)))
  | "tiers" :: kind :: q :: rest => do
      let ts ← parseTiers rest
      let q ← q.toNat?
      if kind = "volume" then (volume ts q).map toString
      else pure (toString ((← tierPrice kind ts) q))
  | "metered" :: kind :: cap :: units :: credits :: rest => do
      let price ← tierPrice kind (← parseTiers rest)
      let cap ← if cap = "none" then some none else (some <$> cap.toNat?)
      pure (toString (meteredCharge price scale cap (← units.toNat?) (← credits.toNat?)))
  | _ => none

partial def loop (stdin : IO.FS.Stream) (stdout : IO.FS.Stream) : IO Unit := do
  let line ← stdin.getLine
  if line.isEmpty then return
  let words := (line.trimAscii.toString.splitOn " ").filter (· ≠ "")
  stdout.putStrLn ((answer words).getD "error")
  stdout.flush
  loop stdin stdout

def main : IO Unit := do
  loop (← IO.getStdin) (← IO.getStdout)
