---------------------------- MODULE UsageBilling ----------------------------
(***************************************************************************)
(* Billing a customer's metered usage, as in                               *)
(* BillingEntryService._create_order_items_from_reducers                   *)
(* (polar/billing_entry/service.py) and ReducerBucketRepository.           *)
(* mark_ids_as_billed (polar/reducer/bucket_repository.py).                *)
(*                                                                         *)
(*  1. seal_usage reads the customer's unbilled buckets for the meter.     *)
(*  2. A `paid_on_creation` (sync) order charges the card right away.      *)
(*  3. mark_as_billed sets billed_at only on buckets still unbilled and    *)
(*     returns how many it marked. If another order got there first:      *)
(*       - a background order raises and rolls back, to be retried;        *)
(*       - a sync order is already paid: the code logs an error and goes   *)
(*         on.                                                             *)
(*                                                                         *)
(* SameSubscription = TRUE: both orders are for one subscription, so the   *)
(* subscription row lock (FOR UPDATE) serializes them. FALSE: two orders   *)
(* that are not serialized read the same customer buckets, e.g. two        *)
(* subscriptions of one customer on one meter.                             *)
(* CheckRowcount = FALSE removes the `billed != len(bucket_ids)` check.    *)
(* OwnedWindows = TRUE: each bucket's time belongs to one subscription     *)
(* (resolve_ownership: the earliest started one covering it), and an order *)
(* seals only its own subscription's windows (select_settlement_windows).  *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS Orders, Sync, NumBuckets, MaxRetries, SameSubscription, CheckRowcount, OwnedWindows,
          FirstOrder

None == "none"
Buckets == 1..NumBuckets

VARIABLES
    closed,    \* buckets 1..closed hold usage that can be billed
    billedBy,  \* ReducerBucket.order_id, or None while billed_at IS NULL
    pc,        \* "idle", "sealed", "paid", "done"
    seen,      \* buckets the order's seal read
    charged,   \* buckets each order takes money for (its metered line items)
    lock,      \* holder of the subscription row lock, or None
    retries

vars == <<closed, billedBy, pc, seen, charged, lock, retries>>

Init ==
    /\ closed = 0
    /\ billedBy = [b \in Buckets |-> None]
    /\ pc = [o \in Orders |-> "idle"]
    /\ seen = [o \in Orders |-> {}]
    /\ charged = [o \in Orders |-> {}]
    /\ lock = None
    /\ retries = 0

\* Usage arrives and a bucket closes.
Close ==
    /\ closed < NumBuckets
    /\ closed' = closed + 1
    /\ UNCHANGED <<billedBy, pc, seen, charged, lock, retries>>

Unbilled == {b \in 1..closed : billedBy[b] = None}

\* A fixed split of time between two subscriptions: alternating buckets.
Owner(b) == IF b % 2 = 1 THEN FirstOrder ELSE CHOOSE o \in Orders \ {FirstOrder} : TRUE
Sealable(o) == IF OwnedWindows THEN {b \in Unbilled : Owner(b) = o} ELSE Unbilled

Seal(o) ==
    /\ pc[o] = "idle"
    /\ SameSubscription => lock = None
    /\ Sealable(o) /= {}
    /\ seen' = [seen EXCEPT ![o] = Sealable(o)]
    /\ pc' = [pc EXCEPT ![o] = "sealed"]
    /\ lock' = IF SameSubscription THEN o ELSE lock
    /\ UNCHANGED <<closed, billedBy, charged, retries>>

\* payment_mode == sync: the payment is taken before the buckets are marked.
Pay(o) ==
    /\ o \in Sync
    /\ pc[o] = "sealed"
    /\ pc' = [pc EXCEPT ![o] = "paid"]
    /\ charged' = [charged EXCEPT ![o] = @ \cup seen[o]]
    /\ UNCHANGED <<closed, billedBy, seen, lock, retries>>

Release(o) == IF lock = o THEN None ELSE lock

Mark(o) ==
    /\ \/ pc[o] = "sealed" /\ o \notin Sync
       \/ pc[o] = "paid"
    /\ LET fresh == {b \in seen[o] : billedBy[b] = None}
       IN IF fresh = seen[o] \/ ~CheckRowcount \/ o \in Sync
            THEN \* commit: the order bills what it read (sync logs on a conflict)
                 /\ billedBy' = [b \in Buckets |-> IF b \in fresh THEN o ELSE billedBy[b]]
                 /\ charged' = [charged EXCEPT ![o] = @ \cup seen[o]]
                 /\ pc' = [pc EXCEPT ![o] = "done"]
                 /\ UNCHANGED retries
            ELSE \* ReducerUsageAlreadyBilled: roll back and retry the order
                 /\ retries < MaxRetries
                 /\ retries' = retries + 1
                 /\ pc' = [pc EXCEPT ![o] = "idle"]
                 /\ UNCHANGED <<billedBy, charged>>
    /\ lock' = Release(o)
    /\ UNCHANGED <<closed, seen>>

\* A finished order bills later usage as a new order (next cycle, next change).
Next_Order(o) ==
    /\ pc[o] = "done"
    /\ Sealable(o) /= {}
    /\ pc' = [pc EXCEPT ![o] = "idle"]
    /\ seen' = [seen EXCEPT ![o] = {}]
    /\ UNCHANGED <<closed, billedBy, charged, lock, retries>>

Next ==
    \/ Close
    \/ \E o \in Orders : Seal(o) \/ Pay(o) \/ Mark(o) \/ Next_Order(o)

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
\* No usage bucket is charged by two orders.
NoDoubleBilling ==
    \A b \in Buckets : \A o1, o2 \in Orders :
        (o1 /= o2 /\ b \in charged[o1]) => b \notin charged[o2]

\* A bucket marked as billed is charged by the order it points at.
BilledMeansCharged ==
    \A b \in Buckets : billedBy[b] /= None => b \in charged[billedBy[b]]
=============================================================================
