import PolarSpec

/-!
Line-based oracle for differential testing. One query per line on stdin,
one answer per line on stdout:

    pct <amount> <basis_points>
    fixed <fixed> <amount>
    prorate <net> <remaining_seconds> <total_seconds>
    alloc <fixed> <amount_1> ... <amount_n>
-/

open PolarSpec

def answer : List String → Option String
  | ["pct", a, bp] => do pure (toString (percentDiscount (← a.toNat?) (← bp.toNat?)))
  | ["fixed", f, a] => do pure (toString (fixedDiscount (← f.toNat?) (← a.toNat?)))
  | ["prorate", n, r, t] => do
      pure (toString (prorate (← n.toNat?) (← r.toNat?) (← t.toNat?)))
  | "alloc" :: f :: amounts => do
      let shares := allocate (← f.toNat?) (← amounts.mapM String.toNat?)
      pure (" ".intercalate (shares.map toString))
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
