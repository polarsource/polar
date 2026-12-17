--------------------------- MODULE CatalogMigration ---------------------------
(***************************************************************************)
(* A catalog migration, as in CatalogMigrationService.run_batch /          *)
(* _migrate_subscriptions (polar/catalog_migration/service.py).            *)
(*                                                                         *)
(* Each batch selects, FOR UPDATE and in id order after the cursor, the    *)
(* subscriptions that are movable: on an archived version, not canceling,  *)
(* with no pending change. It schedules a switch to the live version at    *)
(* the next renewal (pending = "migration") and moves the cursor to the    *)
(* last id selected. A short batch ends the migration.                     *)
(*                                                                         *)
(* Meanwhile customers cancel, un-cancel and schedule their own changes,   *)
(* and renewals apply pending changes.                                     *)
(*                                                                         *)
(* ForUpdate = FALSE splits the batch into a read and a later write, as if *)
(* the rows were not locked.                                               *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS NumSubscriptions, BatchSize, ForUpdate, MaxEvents

Subs == 1..NumSubscriptions

VARIABLES
    version,    \* "archived" or "live" product version
    canceling,  \* cancel_at_period_end
    pending,    \* "none", "migration" or "customer"
    cursor,     \* last_subscription_id
    phase,      \* "running", "selected" (only without FOR UPDATE), "done"
    selected,   \* rows the current batch read
    overwrote,  \* history: the migration replaced a customer's pending change
    blocked,    \* history: subscriptions that were not movable at some point
    events

vars == <<version, canceling, pending, cursor, phase, selected, overwrote, blocked, events>>

Movable(s) == version[s] = "archived" /\ ~canceling[s] /\ pending[s] = "none"

Init ==
    /\ version \in [Subs -> {"archived", "live"}]
    /\ canceling \in [Subs -> BOOLEAN]
    /\ pending \in [Subs -> {"none", "customer"}]
    /\ cursor = 0
    /\ phase = "running"
    /\ selected = {}
    /\ overwrote = FALSE
    /\ blocked = {s \in Subs : ~Movable(s)}
    /\ events = 0

\* The first BatchSize movable rows after the cursor, in id order.
Batch ==
    LET candidates == {s \in Subs : s > cursor /\ Movable(s)}
    IN {s \in candidates : Cardinality({t \in candidates : t < s}) < BatchSize}

Max(S) == CHOOSE m \in S : \A s \in S : s <= m

Apply(rows) ==
    /\ pending' = [s \in Subs |-> IF s \in rows THEN "migration" ELSE pending[s]]
    /\ overwrote' = (overwrote \/ \E s \in rows : pending[s] /= "none")
    /\ cursor' = IF rows = {} THEN cursor ELSE Max(rows)
    /\ phase' = IF Cardinality(rows) < BatchSize THEN "done" ELSE "running"

RunBatch ==
    /\ phase = "running"
    /\ IF ForUpdate
         THEN /\ Apply(Batch)
              /\ UNCHANGED selected
         ELSE /\ selected' = Batch
              /\ phase' = "selected"
              /\ UNCHANGED <<pending, overwrote, cursor>>
    /\ UNCHANGED <<version, canceling, blocked, events>>

WriteBatch ==
    /\ phase = "selected"
    /\ Apply(selected)
    /\ selected' = {}
    /\ UNCHANGED <<version, canceling, blocked, events>>

Env(change) ==
    /\ events < MaxEvents
    /\ events' = events + 1
    /\ change
    /\ blocked' = blocked \cup {s \in Subs : ~Movable(s)'}
    /\ UNCHANGED <<cursor, phase, selected, overwrote>>

Cancel(s) == Env(/\ ~canceling[s]
                 /\ canceling' = [canceling EXCEPT ![s] = TRUE]
                 /\ UNCHANGED <<version, pending>>)

Uncancel(s) == Env(/\ canceling[s]
                   /\ canceling' = [canceling EXCEPT ![s] = FALSE]
                   /\ UNCHANGED <<version, pending>>)

ScheduleChange(s) == Env(/\ pending[s] = "none"
                         /\ pending' = [pending EXCEPT ![s] = "customer"]
                         /\ UNCHANGED <<version, canceling>>)

Renew(s) == Env(/\ pending[s] /= "none"
                /\ version' = [version EXCEPT ![s] = "live"]
                /\ pending' = [pending EXCEPT ![s] = "none"]
                /\ UNCHANGED canceling)

Next ==
    \/ RunBatch
    \/ WriteBatch
    \/ \E s \in Subs : Cancel(s) \/ Uncancel(s) \/ ScheduleChange(s) \/ Renew(s)

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
\* A customer's scheduled change is never replaced by the migration.
KeepsCustomerChanges == ~overwrote

\* Once done, every subscription that stayed movable throughout is switching
\* (or already switched).
SwitchesEveryoneMovable ==
    phase = "done" =>
        \A s \in Subs \ blocked : pending[s] = "migration" \/ version[s] = "live"

\* Stronger: once done, no movable subscription is left on an archived version.
LeavesNoOneBehind ==
    phase = "done" => \A s \in Subs : ~Movable(s)
=============================================================================
