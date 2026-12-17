------------------------- MODULE SubscriptionCycle -------------------------
(***************************************************************************)
(* Renewal of one subscription, as done by polar/subscription/scheduler.py *)
(* and the `subscription.cycle` actor in polar/subscription/tasks.py.      *)
(*                                                                         *)
(*  - The scheduler claims a due subscription with a conditional UPDATE    *)
(*    (scheduler_locked_at IS NULL) and enqueues one cycle message.        *)
(*  - Dramatiq delivers at least once: a worker can crash (message comes   *)
(*    back) or exceed its time limit while still running (message comes    *)
(*    back and the first worker keeps going).                              *)
(*  - The worker loads the row FOR UPDATE, checks current_period_end <=    *)
(*    now, bills the period, advances it and releases the scheduler lock.  *)
(*                                                                         *)
(* Two switches remove one guard each, to show which ones are load-bearing:*)
(*  ForUpdate = FALSE   read and write in separate steps (no row lock)     *)
(*  DueCheck  = FALSE   trust the message and skip the due check           *)
(*                                                                         *)
(* Periods have length 1: the period ending at `periodEnd` started at      *)
(* periodEnd - 1, and a renewal bills the period starting at periodEnd.    *)
(***************************************************************************)
EXTENDS Naturals, Sequences

CONSTANTS Workers, MaxTime, MaxRedeliveries, ForUpdate, DueCheck

VARIABLES
    now,          \* wall clock
    periodEnd,    \* subscriptions.current_period_end
    locked,       \* subscriptions.scheduler_locked_at IS NOT NULL
    available,    \* cycle messages waiting in the broker
    redeliveries, \* crashes and timeouts so far (bounds the model)
    charges,      \* start of the period billed by each renewal, in order
    pc,           \* worker step: "idle", "read" (only without FOR UPDATE), "done"
    holds,        \* worker still owns its message (not yet redelivered)
    snapshot      \* current_period_end as read by the worker

vars == <<now, periodEnd, locked, available, redeliveries, charges, pc, holds, snapshot>>

Init ==
    /\ now = 0
    /\ periodEnd = 1
    /\ locked = FALSE
    /\ available = 0
    /\ redeliveries = 0
    /\ charges = <<>>
    /\ pc = [w \in Workers |-> "idle"]
    /\ holds = [w \in Workers |-> FALSE]
    /\ snapshot = [w \in Workers |-> 0]

Tick ==
    /\ now < MaxTime
    /\ now' = now + 1
    /\ UNCHANGED <<periodEnd, locked, available, redeliveries, charges, pc, holds, snapshot>>

\* get_due_jobs() + remove_job(): UPDATE ... WHERE scheduler_locked_at IS NULL
SchedulerClaim ==
    /\ periodEnd <= now
    /\ ~locked
    /\ locked' = TRUE
    /\ available' = available + 1
    /\ UNCHANGED <<now, periodEnd, redeliveries, charges, pc, holds, snapshot>>

Deliver(w) ==
    /\ pc[w] = "idle"
    /\ available > 0
    /\ available' = available - 1
    /\ holds' = [holds EXCEPT ![w] = TRUE]
    /\ IF ForUpdate
         THEN pc' = [pc EXCEPT ![w] = "locked"]
         ELSE /\ pc' = [pc EXCEPT ![w] = "read"]
              /\ snapshot' = [snapshot EXCEPT ![w] = periodEnd]
    /\ UNCHANGED <<now, periodEnd, locked, redeliveries, charges>>
    /\ ForUpdate => UNCHANGED snapshot

\* Commit of the cycle transaction. With FOR UPDATE the row is read inside it.
Commit(w) ==
    /\ pc[w] \in {"locked", "read"}
    /\ LET seen == IF ForUpdate THEN periodEnd ELSE snapshot[w]
           due  == ~DueCheck \/ seen <= now
       IN /\ IF due
               THEN /\ charges' = Append(charges, seen)
                    /\ periodEnd' = seen + 1
               ELSE UNCHANGED <<charges, periodEnd>>
          /\ locked' = FALSE
    /\ pc' = [pc EXCEPT ![w] = "done"]
    /\ UNCHANGED <<now, available, redeliveries, holds, snapshot>>

Ack(w) ==
    /\ pc[w] = "done"
    /\ pc' = [pc EXCEPT ![w] = "idle"]
    /\ holds' = [holds EXCEPT ![w] = FALSE]
    /\ UNCHANGED <<now, periodEnd, locked, available, redeliveries, charges, snapshot>>

\* Worker dies before acking; an uncommitted transaction rolls back.
Crash(w) ==
    /\ pc[w] /= "idle"
    /\ holds[w]
    /\ redeliveries < MaxRedeliveries
    /\ redeliveries' = redeliveries + 1
    /\ available' = available + 1
    /\ pc' = [pc EXCEPT ![w] = "idle"]
    /\ holds' = [holds EXCEPT ![w] = FALSE]
    /\ UNCHANGED <<now, periodEnd, locked, charges, snapshot>>

\* Time limit / lost heartbeat: the message is redelivered, the worker keeps running.
Timeout(w) ==
    /\ pc[w] \in {"locked", "read"}
    /\ holds[w]
    /\ redeliveries < MaxRedeliveries
    /\ redeliveries' = redeliveries + 1
    /\ available' = available + 1
    /\ holds' = [holds EXCEPT ![w] = FALSE]
    /\ UNCHANGED <<now, periodEnd, locked, charges, pc, snapshot>>

Next ==
    \/ Tick
    \/ SchedulerClaim
    \/ \E w \in Workers : Deliver(w) \/ Commit(w) \/ Ack(w) \/ Crash(w) \/ Timeout(w)

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Properties *)

\* A period is never billed twice.
NoDoubleCharge ==
    \A i, j \in 1..Len(charges) : i /= j => charges[i] /= charges[j]

\* A period is never billed before it starts.
NoChargeAhead ==
    \A i \in 1..Len(charges) : charges[i] <= now

\* Every renewal advanced the period exactly once.
LedgerMatchesPeriod ==
    Len(charges) = periodEnd - 1

TypeOK ==
    /\ now \in 0..MaxTime
    /\ locked \in BOOLEAN
    /\ pc \in [Workers -> {"idle", "locked", "read", "done"}]
=============================================================================
