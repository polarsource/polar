--------------------------- MODULE ReducerBilling ---------------------------
(*
  Formal specification of Polar's reducer bucketing and metered billing protocol
  across all AggregationModes:
    - "numeric": Count, Sum, Avg, Min, Max  (summary: count, sum, min, max)
    - "unique":  Unique                     (summary: count, hashes)
    - "last":    Last                       (summary: count, last, last_at)

  Maps directly to:
    - server/polar/event/service.py           (ingest -> insert_staged_batch + rollup)
    - server/polar/reducer/service.py         (rollup, sync_bucket, seal_usage, mark_as_billed)
    - server/polar/reducer/buckets.py         (add_to_closed_buckets, split_interval,
                                               seal_buckets, sync_bucket_intervals)
    - server/polar/reducer/strategies.py      (Count/Sum/Avg/Min/Max/Unique/LastStrategy)
    - server/polar/reducer/bucket_repository.py (aggregate_events_batch, mark_as_sealed,
                                                 get_unbilled_totals, mark_ids_as_billed)
    - server/polar/billing_entry/service.py   (_create_order_items_from_reducers,
                                               ReducerUsageAlreadyBilled, paid_on_creation)

  Scope:
    Single customer + single usage reducer over NumSlots fixed-size slots of width
    SlotSize. Each event carries a unique id, event timestamp `ts`, value `val \in Values`,
    and ingestion timestamp `ingested_at`.
*)

EXTENDS Integers, FiniteSets, Sequences, TLC

CONSTANTS
    SlotSize,               \* Width of a reducer slot in ticks (e.g. 2; 5 min in prod)
    NumSlots,               \* Number of slots modeled (e.g. 1 or 2)
    MaxTime,                \* Upper bound on logical clock (e.g. 2 or 3)
    MaxEvents,              \* Upper bound on total ingested events (e.g. 2)
    Orders,                 \* Finite set of order IDs (e.g. {"o1", "o2"})
    AggMode,                \* "numeric" | "unique" | "last" (AggregationMode in strategies.py)
    Values,                 \* Non-empty finite set of event values (e.g. {1} or {1, 2})
    AllowPaidOnCreation,    \* Model paid_on_creation=True branch in billing_entry/service.py
    AllowNonAtomicIngest,   \* Model MVCC window between insert_staged_batch and rollup commit
    AllowActiveSlotSeal,    \* TRUE = seal/order cutoff can fall inside the active (hot) slot
    StrictWallClock         \* TRUE = strictly monotonic wallSeq; FALSE = shared `now` (allows equal timestamps)

ASSUME SlotSize \in Nat /\ SlotSize > 0
ASSUME NumSlots \in Nat /\ NumSlots > 0
ASSUME MaxTime \in Nat /\ MaxTime >= NumSlots * SlotSize
ASSUME MaxEvents \in Nat /\ MaxEvents > 0
ASSUME AggMode \in {"numeric", "unique", "last"}
ASSUME Values # {} /\ \A v \in Values : v \in Int /\ v # -999
ASSUME AllowPaidOnCreation \in BOOLEAN
ASSUME AllowNonAtomicIngest \in BOOLEAN
ASSUME AllowActiveSlotSeal \in BOOLEAN
ASSUME StrictWallClock \in BOOLEAN

NONE == -1
NONE_VAL == -999
NO_ORDER == "none"

Horizon == NumSlots * SlotSize
Timestamps == 0..(Horizon - 1)
Boundaries == 0..Horizon
SlotStarts == { k * SlotSize : k \in 0..(NumSlots - 1) }

VARIABLES
    now,            \* Logical slot clock in 0..MaxTime
    wallSeq,        \* Monotonic wall-clock counter (used when StrictWallClock = TRUE)
    nextEventId,    \* Next event id to assign in 1..(MaxEvents + 1)
    events,         \* Set of committed events: [id, ts, val, ingested_at]
    pendingIngest,  \* Set of uncommitted events (only non-empty if AllowNonAtomicIngest)
    syncedSlots,    \* Slots that have been synced via SyncSlot after closing
    buckets,        \* Set of ReducerBucket rows:
                    \*   [start, end, gen, summary, synced, sealed_at, order_id]
    orders          \* Function [Orders -> OrderRecord]

vars == <<now, wallSeq, nextEventId, events, pendingIngest, syncedSlots, buckets, orders>>

WallNow == IF StrictWallClock THEN wallSeq ELSE now
NextWallSeq == IF StrictWallClock THEN wallSeq + 1 ELSE wallSeq

-----------------------------------------------------------------------------
(* Pure helpers & aggregation monoids *)

SlotStart(t) == (t \div SlotSize) * SlotSize
CurrentSlotStart == SlotStart(now)

BucketKey(b) == <<b.start, b.gen>>

MaxSet(S) == CHOOSE x \in S : \A y \in S : x >= y
MinSet(S) == CHOOSE x \in S : \A y \in S : x <= y

EmptySummary ==
    IF AggMode = "numeric" THEN
        [count |-> 0, sum |-> 0, min |-> NONE_VAL, max |-> NONE_VAL]
    ELSE IF AggMode = "unique" THEN
        [count |-> 0, hashes |-> {}]
    ELSE
        [count |-> 0, last |-> NONE_VAL, last_at |-> NONE]

SingleEventSummary(ev) ==
    IF AggMode = "numeric" THEN
        [count |-> 1, sum |-> ev.val, min |-> ev.val, max |-> ev.val]
    ELSE IF AggMode = "unique" THEN
        [count |-> 1, hashes |-> {ev.val}]
    ELSE
        [count |-> 1, last |-> ev.val, last_at |-> ev.ts]

\* Matches `strategy.merge_into_bucket(bucket, single_event_delta)` in strategies.py.
MergeIntoSummary(s, ev) ==
    IF AggMode = "numeric" THEN [
        count |-> s.count + 1,
        sum   |-> s.sum + ev.val,
        min   |-> IF s.min = NONE_VAL \/ ev.val < s.min THEN ev.val ELSE s.min,
        max   |-> IF s.max = NONE_VAL \/ ev.val > s.max THEN ev.val ELSE s.max
    ]
    ELSE IF AggMode = "unique" THEN [
        count  |-> s.count + 1,
        hashes |-> s.hashes \cup {ev.val}
    ]
    ELSE [
        count   |-> s.count + 1,
        last    |-> IF s.last_at = NONE
                       \/ ev.ts > s.last_at
                       \/ (ev.ts = s.last_at /\ ev.val > s.last)
                    THEN ev.val ELSE s.last,
        last_at |-> IF s.last_at = NONE \/ ev.ts > s.last_at THEN ev.ts ELSE s.last_at
    ]

RECURSIVE SumEventVals(_)
SumEventVals(Es) ==
    IF Es = {} THEN 0
    ELSE LET e == CHOOSE x \in Es : TRUE
         IN e.val + SumEventVals(Es \ {e})

\* Matches ORDER BY timestamp DESC, last DESC in _aggregate_matched_events (PR #18499).
EventAfter(e1, e2) ==
    \/ e1.ts > e2.ts
    \/ (e1.ts = e2.ts /\ e1.val > e2.val)
    \/ (e1.ts = e2.ts /\ e1.val = e2.val /\ e1.id > e2.id)

LatestEvent(Es) ==
    CHOOSE e \in Es : \A other \in Es : other = e \/ EventAfter(e, other)

\* Matches `_aggregate_matched_events` in bucket_repository.py:242-281.
AggregateEventSet(Es) ==
    IF Es = {} THEN EmptySummary
    ELSE IF AggMode = "numeric" THEN [
        count |-> Cardinality(Es),
        sum   |-> SumEventVals(Es),
        min   |-> MinSet({ e.val : e \in Es }),
        max   |-> MaxSet({ e.val : e \in Es })
    ]
    ELSE IF AggMode = "unique" THEN [
        count  |-> Cardinality(Es),
        hashes |-> { e.val : e \in Es }
    ]
    ELSE LET latest == LatestEvent(Es)
         IN [count |-> Cardinality(Es), last |-> latest.val, last_at |-> latest.ts]

RECURSIVE SumBucketCounts(_)
SumBucketCounts(B) ==
    IF B = {} THEN 0
    ELSE LET b == CHOOSE x \in B : TRUE
         IN b.summary.count + SumBucketCounts(B \ {b})

RECURSIVE SumBucketSums(_)
SumBucketSums(B) ==
    IF B = {} THEN 0
    ELSE LET b == CHOOSE x \in B : TRUE
         IN b.summary.sum + SumBucketSums(B \ {b})

RECURSIVE SumOrderCounts(_)
SumOrderCounts(Os) ==
    IF Os = {} THEN 0
    ELSE LET o == CHOOSE x \in Os : TRUE
         IN orders[o].billed_summary.count + SumOrderCounts(Os \ {o})

RECURSIVE SumOrderSums(_)
SumOrderSums(Os) ==
    IF Os = {} THEN 0
    ELSE LET o == CHOOSE x \in Os : TRUE
         IN orders[o].billed_summary.sum + SumOrderSums(Os \ {o})

\* Matches `_latest_last_lateral` ORDER BY last_at DESC, last DESC (PR #18499).
BucketLastAfter(b1, b2) ==
    \/ b1.summary.last_at > b2.summary.last_at
    \/ (b1.summary.last_at = b2.summary.last_at /\ b1.summary.last > b2.summary.last)
    \/ (b1.summary.last_at = b2.summary.last_at /\ b1.summary.last = b2.summary.last /\ b1.gen > b2.gen)
    \/ (b1.summary.last_at = b2.summary.last_at /\ b1.summary.last = b2.summary.last /\ b1.gen = b2.gen /\ b1.start > b2.start)

\* Matches `_bucket_summary_select` in bucket_repository.py:366-402.
MergeBuckets(B) ==
    IF B = {} THEN EmptySummary
    ELSE IF AggMode = "numeric" THEN
        LET mins == { b.summary.min : b \in { x \in B : x.summary.min # NONE_VAL } }
            maxs == { b.summary.max : b \in { x \in B : x.summary.max # NONE_VAL } }
        IN [
            count |-> SumBucketCounts(B),
            sum   |-> SumBucketSums(B),
            min   |-> IF mins = {} THEN NONE_VAL ELSE MinSet(mins),
            max   |-> IF maxs = {} THEN NONE_VAL ELSE MaxSet(maxs)
        ]
    ELSE IF AggMode = "unique" THEN [
        count  |-> SumBucketCounts(B),
        hashes |-> UNION { b.summary.hashes : b \in B }
    ]
    ELSE LET nonEmpty == { b \in B : b.summary.last_at # NONE }
         IN IF nonEmpty = {} THEN
                [count |-> SumBucketCounts(B), last |-> NONE_VAL, last_at |-> NONE]
            ELSE LET best == CHOOSE b \in nonEmpty :
                                 \A other \in nonEmpty : other = b \/ BucketLastAfter(b, other)
                 IN [
                     count   |-> SumBucketCounts(B),
                     last    |-> best.summary.last,
                     last_at |-> best.summary.last_at
                 ]

\* Distinct [start, end) intervals currently dividing slot `slotStart`, or the whole
\* slot if no bucket rows exist in it yet. Matches `get_slot_intervals` in buckets.py.
SlotIntervals(B, slotStart) ==
    LET inSlot == { b \in B : b.start >= slotStart /\ b.start < slotStart + SlotSize }
    IN IF inSlot = {}
       THEN { <<slotStart, slotStart + SlotSize>> }
       ELSE { <<b.start, b.end>> : b \in inSlot }

\* Latest generation bucket at `start`.
BucketsAtStart(B, s) == { b \in B : b.start = s }

HasBucketAt(B, s) == BucketsAtStart(B, s) # {}

LatestBucketAt(B, s) ==
    LET bs == BucketsAtStart(B, s)
        maxG == MaxSet({ b.gen : b \in bs })
    IN CHOOSE b \in bs : b.gen = maxG

\* Matches `_latest_sealed_at_subquery` in bucket_repository.py.
LatestSealedAt(B, s) ==
    LET sealed == { b.sealed_at : b \in { x \in B : x.start = s /\ x.sealed_at # NONE } }
    IN IF sealed = {} THEN NONE ELSE MaxSet(sealed)

\* Matches `aggregate_events_batch` in bucket_repository.py:555-558:
\* aggregates committed events in [s, e) with ingested_at > latest_sealed_at (when sealed).
AggregateEvents(E, s, e, sealedAt) ==
    AggregateEventSet({
        ev \in E :
            ev.ts >= s /\ ev.ts < e /\
            (sealedAt = NONE \/ ev.ingested_at > sealedAt)
    })

\* When adding an event to a closed slot that already has a sealed generation,
\* advance its ingested_at past latest_sealed_at while holding the slot lock so
\* subsequent syncs/seals (which filter ingested_at > latest_sealed_at) never drop it.
\* Matches `advance_events_ingested_at` called from `add_to_closed_buckets`.
AdjustClosedEvent(B, ev) ==
    LET sStart == SlotStart(ev.ts)
        intervals == SlotIntervals(B, sStart)
        iv == CHOOSE p \in intervals : p[1] <= ev.ts /\ ev.ts < p[2]
        sealedAt == LatestSealedAt(B, iv[1])
    IN IF sealedAt # NONE /\ ev.ingested_at <= sealedAt
       THEN [ev EXCEPT !.ingested_at = sealedAt + 1]
       ELSE ev

\* Apply `add_to_closed_buckets` for a single event `ev` (buckets.py:271-389).
AddToClosedBuckets(B, ev) ==
    LET sStart == SlotStart(ev.ts)
        intervals == SlotIntervals(B, sStart)
        iv == CHOOSE p \in intervals : p[1] <= ev.ts /\ ev.ts < p[2]
        s == iv[1]
        e == iv[2]
    IN IF HasBucketAt(B, s) THEN
           LET latest == LatestBucketAt(B, s)
           IN IF latest.sealed_at = NONE THEN
                  (B \ {latest}) \cup { [latest EXCEPT !.summary = MergeIntoSummary(@, ev)] }
              ELSE
                  B \cup { [
                      start     |-> s,
                      end       |-> e,
                      gen       |-> latest.gen + 1,
                      summary   |-> SingleEventSummary(ev),
                      synced    |-> FALSE,
                      sealed_at |-> NONE,
                      order_id  |-> NO_ORDER
                  ] }
       ELSE
           B \cup { [
               start     |-> s,
               end       |-> e,
               gen       |-> 1,
               summary   |-> SingleEventSummary(ev),
               synced    |-> FALSE,
               sealed_at |-> NONE,
               order_id  |-> NO_ORDER
           ] }

\* Whether boundary `at` can be made a bucket boundary (split_interval in buckets.py:151-188).
CanSplitAt(B, at) ==
    IF at \in SlotStarts \/ at = Horizon THEN TRUE
    ELSE LET intervals == SlotIntervals(B, SlotStart(at))
             iv == CHOOSE p \in intervals : p[1] <= at /\ at < p[2]
             s == iv[1]
         IN IF s = at THEN TRUE
            ELSE IF ~HasBucketAt(B, s) THEN TRUE
            ELSE LET latest == LatestBucketAt(B, s)
                 IN latest.sealed_at = NONE /\ latest.gen = 1

\* Split the interval containing `at` into [s, at) and [at, e) (buckets.py:189-228).
SplitAt(B, E, at) ==
    IF at \in SlotStarts \/ at = Horizon THEN B
    ELSE LET intervals == SlotIntervals(B, SlotStart(at))
             iv == CHOOSE p \in intervals : p[1] <= at /\ at < p[2]
             s == iv[1]
             e == iv[2]
         IN IF s = at THEN B
            ELSE LET beforeSummary == AggregateEvents(E, s, at, NONE)
                     afterSummary  == AggregateEvents(E, at, e, NONE)
                 IN IF ~HasBucketAt(B, s) THEN
                        B \cup {
                            [start |-> s,  end |-> at, gen |-> 1, summary |-> beforeSummary,
                             synced |-> FALSE, sealed_at |-> NONE, order_id |-> NO_ORDER],
                            [start |-> at, end |-> e,  gen |-> 1, summary |-> afterSummary,
                             synced |-> FALSE, sealed_at |-> NONE, order_id |-> NO_ORDER]
                        }
                    ELSE
                        LET latest == LatestBucketAt(B, s)
                        IN (B \ {latest}) \cup {
                            [latest EXCEPT !.end = at, !.summary = beforeSummary],
                            [start |-> at, end |-> e, gen |-> 1, summary |-> afterSummary,
                             synced |-> latest.synced, sealed_at |-> NONE, order_id |-> NO_ORDER]
                        }

\* Recompute unsynced open buckets (all generations, bounded by latest_sealed_at)
\* and mark all open buckets in (since, until] sealed.
\* Each sealed bucket's sealed_at is at least the latest ingested_at of events
\* in its [start, end) interval (`mark_as_sealed` in bucket_repository.py).
SealRange(B, E, since, until, sealTime) ==
    {
        IF b.sealed_at = NONE /\ b.end <= until /\ b.end > since THEN
            LET ivEvents == { ev \in E : ev.ts >= b.start /\ ev.ts < b.end }
                maxIng == IF ivEvents = {} THEN NONE ELSE MaxSet({ ev.ingested_at : ev \in ivEvents })
                effSealTime == IF maxIng > sealTime THEN maxIng ELSE sealTime
            IN IF ~b.synced THEN
                LET prevSealed == IF b.gen = 1 THEN NONE ELSE LatestSealedAt(B, b.start)
                    recomputed == AggregateEvents(E, b.start, b.end, prevSealed)
                IN IF recomputed.count > 0 THEN
                       [b EXCEPT !.summary = recomputed, !.synced = TRUE, !.sealed_at = effSealTime]
                   ELSE
                       [b EXCEPT !.sealed_at = effSealTime]
            ELSE
                [b EXCEPT !.sealed_at = effSealTime]
        ELSE b
        : b \in B
    }

\* Apply `sync_bucket_intervals` for a single interval <<s, e>> (buckets.py:528-587).
SyncOneInterval(B, E, s, e) ==
    LET sealedAt   == LatestSealedAt(B, s)
        aggSummary == AggregateEvents(E, s, e, sealedAt)
    IN IF aggSummary.count = 0 THEN B
       ELSE IF HasBucketAt(B, s) THEN
           LET latest == LatestBucketAt(B, s)
           IN IF latest.sealed_at = NONE THEN
                  (B \ {latest}) \cup { [latest EXCEPT !.summary = aggSummary, !.synced = TRUE] }
              ELSE
                  B \cup { [
                      start     |-> s,
                      end       |-> e,
                      gen       |-> latest.gen + 1,
                      summary   |-> aggSummary,
                      synced    |-> TRUE,
                      sealed_at |-> NONE,
                      order_id  |-> NO_ORDER
                  ] }
       ELSE
           B \cup { [
               start     |-> s,
               end       |-> e,
               gen       |-> 1,
               summary   |-> aggSummary,
               synced    |-> TRUE,
               sealed_at |-> NONE,
               order_id  |-> NO_ORDER
           ] }

RECURSIVE SyncIntervals(_, _, _)
SyncIntervals(B, E, ivs) ==
    IF ivs = {} THEN B
    ELSE LET iv == CHOOSE p \in ivs : TRUE
         IN SyncIntervals(SyncOneInterval(B, E, iv[1], iv[2]), E, ivs \ {iv})

-----------------------------------------------------------------------------
(* Initial state *)

UnusedOrder == [
    status         |-> "unused",
    paid_on_create |-> FALSE,
    window_start   |-> 0,
    window_end     |-> 0,
    snapshot_keys  |-> {},
    billed_summary |-> EmptySummary
]

Init ==
    /\ now = 0
    /\ wallSeq = 1
    /\ nextEventId = 1
    /\ events = {}
    /\ pendingIngest = {}
    /\ syncedSlots = {}
    /\ buckets = {}
    /\ orders = [o \in Orders |-> UnusedOrder]

-----------------------------------------------------------------------------
(* Actions *)

\* Advance logical clock.
Tick ==
    /\ now < MaxTime
    /\ now' = now + 1
    /\ UNCHANGED <<wallSeq, nextEventId, events, pendingIngest, syncedSlots, buckets, orders>>

\* Atomic event ingest + rollup (event/service.py + reducer/service.py:423-467).
IngestEvent(ts, val) ==
    /\ ~AllowNonAtomicIngest
    /\ nextEventId <= MaxEvents
    /\ ts \in Timestamps
    /\ val \in Values
    /\ ts <= now
    /\ LET rawEv == [id |-> nextEventId, ts |-> ts, val |-> val, ingested_at |-> WallNow]
           ev == IF SlotStart(ts) < CurrentSlotStart
                 THEN AdjustClosedEvent(buckets, rawEv)
                 ELSE rawEv
       IN /\ events' = events \cup {ev}
          /\ buckets' = IF SlotStart(ts) < CurrentSlotStart
                        THEN AddToClosedBuckets(buckets, ev)
                        ELSE buckets
    /\ wallSeq' = NextWallSeq
    /\ nextEventId' = nextEventId + 1
    /\ UNCHANGED <<now, pendingIngest, syncedSlots, orders>>

\* Two-step ingest (only enabled when AllowNonAtomicIngest = TRUE):
\* Step 1: insert_staged_batch assigns ingested_at = WallNow before transaction commits.
StartIngest(ts, val) ==
    /\ AllowNonAtomicIngest
    /\ nextEventId <= MaxEvents
    /\ ts \in Timestamps
    /\ val \in Values
    /\ ts <= now
    /\ pendingIngest' = pendingIngest \cup {
           [id |-> nextEventId, ts |-> ts, val |-> val, ingested_at |-> WallNow]
       }
    /\ wallSeq' = NextWallSeq
    /\ nextEventId' = nextEventId + 1
    /\ UNCHANGED <<now, events, syncedSlots, buckets, orders>>

\* Step 2: rollup runs and the transaction commits.
CommitIngest(rawEv) ==
    /\ AllowNonAtomicIngest
    /\ rawEv \in pendingIngest
    /\ pendingIngest' = pendingIngest \ {rawEv}
    /\ LET ev == IF SlotStart(rawEv.ts) < CurrentSlotStart
                 THEN AdjustClosedEvent(buckets, rawEv)
                 ELSE rawEv
       IN /\ events' = events \cup {ev}
          /\ buckets' = IF SlotStart(ev.ts) < CurrentSlotStart
                        THEN AddToClosedBuckets(buckets, ev)
                        ELSE buckets
    /\ UNCHANGED <<now, wallSeq, nextEventId, syncedSlots, orders>>

\* Cron-driven bucket sync for a closed slot (reducer/service.py:469-523).
SyncSlot(slotStart) ==
    /\ slotStart \in SlotStarts
    /\ slotStart < CurrentSlotStart
    /\ buckets' = SyncIntervals(buckets, events, SlotIntervals(buckets, slotStart))
    /\ syncedSlots' = syncedSlots \cup {slotStart}
    /\ UNCHANGED <<now, wallSeq, nextEventId, events, pendingIngest, orders>>

\* Standalone seal (e.g. reducer.seal after a meter reset, before billing).
SealBuckets(since, until) ==
    /\ since \in Boundaries
    /\ until \in Boundaries
    /\ since < until
    /\ until <= IF AllowActiveSlotSeal THEN now ELSE CurrentSlotStart
    /\ CanSplitAt(buckets, since)
    /\ LET b1 == SplitAt(buckets, events, since)
       IN /\ CanSplitAt(b1, until)
          /\ LET b2 == SplitAt(b1, events, until)
                 bNext == SealRange(b2, events, since, until, WallNow)
             IN /\ bNext # buckets
                /\ buckets' = bNext
    /\ wallSeq' = NextWallSeq
    /\ UNCHANGED <<now, nextEventId, events, pendingIngest, syncedSlots, orders>>

\* Begin billing an order: seal_usage + get_unbilled_totals.
StartOrder(oid, since, until, paidOnCreate) ==
    /\ oid \in Orders
    /\ orders[oid].status = "unused"
    /\ paidOnCreate \in (IF AllowPaidOnCreation THEN {FALSE, TRUE} ELSE {FALSE})
    /\ since \in Boundaries
    /\ until \in Boundaries
    /\ since < until
    /\ until <= IF AllowActiveSlotSeal THEN now ELSE CurrentSlotStart
    /\ CanSplitAt(buckets, since)
    /\ LET b1 == SplitAt(buckets, events, since)
       IN /\ CanSplitAt(b1, until)
          /\ LET b2 == SplitAt(b1, events, until)
                 bSealed == SealRange(b2, events, since, until, WallNow)
                 unbilled == {
                     b \in bSealed :
                         b.sealed_at # NONE /\ b.order_id = NO_ORDER /\
                         b.start >= since /\ b.end <= until
                 }
                 keys == { BucketKey(b) : b \in unbilled }
                 totalSummary == MergeBuckets(unbilled)
             IN /\ buckets' = bSealed
                /\ orders' = [orders EXCEPT ![oid] = [
                       status         |-> "draft",
                       paid_on_create |-> paidOnCreate,
                       window_start   |-> since,
                       window_end     |-> until,
                       snapshot_keys  |-> keys,
                       billed_summary |-> totalSummary
                   ]]
    /\ wallSeq' = NextWallSeq
    /\ UNCHANGED <<now, nextEventId, events, pendingIngest, syncedSlots>>

\* Finish billing an order: reducer.mark_as_billed (billing_entry/service.py:182-195).
FinalizeOrder(oid) ==
    /\ oid \in Orders
    /\ orders[oid].status = "draft"
    /\ LET snap == orders[oid].snapshot_keys
           unmarked == { b \in buckets : BucketKey(b) \in snap /\ b.order_id = NO_ORDER }
       IN IF Cardinality(unmarked) = Cardinality(snap) THEN
              /\ buckets' = {
                     IF BucketKey(b) \in snap THEN [b EXCEPT !.order_id = oid] ELSE b
                     : b \in buckets
                 }
              /\ orders' = [orders EXCEPT ![oid].status = "paid"]
          ELSE IF ~orders[oid].paid_on_create THEN
              /\ buckets' = buckets
              /\ orders' = [orders EXCEPT ![oid].status = "rolled_back"]
          ELSE
              /\ buckets' = {
                     IF BucketKey(b) \in snap /\ b.order_id = NO_ORDER
                     THEN [b EXCEPT !.order_id = oid]
                     ELSE b
                     : b \in buckets
                 }
              /\ orders' = [orders EXCEPT ![oid].status = "paid"]
    /\ UNCHANGED <<now, wallSeq, nextEventId, events, pendingIngest, syncedSlots>>

Next ==
    \/ Tick
    \/ \E ts \in Timestamps, v \in Values : IngestEvent(ts, v)
    \/ \E ts \in Timestamps, v \in Values : StartIngest(ts, v)
    \/ \E ev \in pendingIngest : CommitIngest(ev)
    \/ \E s \in SlotStarts : SyncSlot(s)
    \/ \E since, until \in Boundaries : SealBuckets(since, until)
    \/ \E o \in Orders, since, until \in Boundaries, p \in BOOLEAN :
           StartOrder(o, since, until, p)
    \/ \E o \in Orders : FinalizeOrder(o)

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Safety Invariants *)

\* 1. Structural & uniqueness invariants matching ReducerBucket DB constraints.
UniqueBucketKeys ==
    \A b1, b2 \in buckets :
        BucketKey(b1) = BucketKey(b2) => b1 = b2

ValidSummary(b) ==
    /\ b.summary.count >= 0
    /\ IF AggMode = "numeric" THEN
           /\ b.summary.count = 0 =>
                  b.summary.sum = 0 /\ b.summary.min = NONE_VAL /\ b.summary.max = NONE_VAL
           /\ b.summary.count > 0 =>
                  /\ b.summary.min # NONE_VAL
                  /\ b.summary.max # NONE_VAL
                  /\ b.summary.min <= b.summary.max
       ELSE IF AggMode = "unique" THEN
           /\ b.summary.count = 0 => b.summary.hashes = {}
           /\ b.summary.count > 0 =>
                  b.summary.hashes # {} /\ Cardinality(b.summary.hashes) <= b.summary.count
       ELSE
           /\ b.summary.count = 0 =>
                  b.summary.last = NONE_VAL /\ b.summary.last_at = NONE
           /\ b.summary.count > 0 =>
                  /\ b.summary.last # NONE_VAL
                  /\ b.summary.last_at >= b.start
                  /\ b.summary.last_at < b.end

ValidBucketBounds ==
    \A b \in buckets :
        /\ b.start \in Boundaries
        /\ b.end \in Boundaries
        /\ b.start < b.end
        /\ SlotStart(b.start) = SlotStart(b.end - 1)
        /\ b.gen >= 1
        /\ ValidSummary(b)
        /\ (b.order_id # NO_ORDER => b.sealed_at # NONE)

\* Contiguous generations 1..k with identical [start, end) at each bucket_start.
ConsistentGenerations ==
    \A b \in buckets :
        /\ \A b2 \in buckets : b2.start = b.start => b2.end = b.end
        /\ b.gen > 1 => \E prev \in buckets :
               prev.start = b.start /\ prev.gen = b.gen - 1 /\ prev.sealed_at # NONE

\* 2. Slot Partition Invariant: intervals in every slot are pairwise disjoint and
\*    cover every timestamp in the slot with no gaps or overlaps.
SlotPartition ==
    \A slotStart \in SlotStarts :
        LET ivs == SlotIntervals(buckets, slotStart)
        IN /\ \A t \in slotStart..(slotStart + SlotSize - 1) :
                  Cardinality({ p \in ivs : p[1] <= t /\ t < p[2] }) = 1
           /\ \A p \in ivs : p[1] >= slotStart /\ p[2] <= slotStart + SlotSize /\ p[1] < p[2]

\* 3. No Double Billing:
\*    - Paid orders' billed_summary equals MergeBuckets over the buckets they own
\*      (verifies count, sum, avg, min, max, unique hashes, and last simultaneously).
\*    - No two paid orders claim the same <<start, gen>> bucket key.
NoDoubleBilling ==
    LET paidOrders == { o \in Orders : orders[o].status = "paid" }
    IN /\ \A o1, o2 \in paidOrders :
              o1 # o2 => (orders[o1].snapshot_keys \cap orders[o2].snapshot_keys = {})
       /\ \A o \in paidOrders :
              orders[o].billed_summary =
                  MergeBuckets({ b \in buckets : b.order_id = o })

\* 4. Slot Summary Exactness (generalizes count conservation to every AggregationMode):
\*    Once a closed slot has been synced (and has no uncommitted events),
\*    merging all buckets in that slot (across splits and generations) equals
\*    aggregating all committed events in that slot directly.
SlotUsageConservation ==
    \A slotStart \in syncedSlots :
        LET slotBuckets == { b \in buckets : SlotStart(b.start) = slotStart }
            slotEvents  == { ev \in events : SlotStart(ev.ts) = slotStart }
        IN (pendingIngest = {}) =>
               MergeBuckets(slotBuckets) = AggregateEventSet(slotEvents)

\* 5. Global No-Phantom Usage:
\*    - Total count across paid orders + unbilled buckets never exceeds committed events.
\*    - Mode-specific soundness: non-negative sum bound, unique hashes subset of events,
\*      min/max/last values must originate from actual committed events.
NoPhantomUsage ==
    LET paidOrders    == { o \in Orders : orders[o].status = "paid" }
        unbilled      == { b \in buckets : b.order_id = NO_ORDER }
        eventVals     == { ev.val : ev \in events }
        nonNegValues  == \A v \in Values : v >= 0
    IN /\ SumOrderCounts(paidOrders) + SumBucketCounts(unbilled) <= Cardinality(events)
       /\ IF AggMode = "numeric" THEN
              /\ (nonNegValues =>
                      SumOrderSums(paidOrders) + SumBucketSums(unbilled) <= SumEventVals(events))
              /\ \A b \in buckets :
                     b.summary.count > 0 =>
                         /\ b.summary.min \in eventVals
                         /\ b.summary.max \in eventVals
          ELSE IF AggMode = "unique" THEN
              \A b \in buckets : b.summary.hashes \subseteq eventVals
          ELSE
              \A b \in buckets :
                  b.summary.count > 0 =>
                      \E ev \in events :
                          ev.ts = b.summary.last_at /\ ev.val = b.summary.last /\
                          ev.ts >= b.start /\ ev.ts < b.end

\* Combined safety invariant checked on every reachable state.
Safety ==
    /\ UniqueBucketKeys
    /\ ValidBucketBounds
    /\ ConsistentGenerations
    /\ SlotPartition
    /\ NoDoubleBilling
    /\ SlotUsageConservation
    /\ NoPhantomUsage

-----------------------------------------------------------------------------
(* Action Property — Sealed & Billed Immutability *)

\* Once sealed, a bucket's [start, end), summary, and sealed_at never mutate.
\* Once billed (order_id # NO_ORDER), its order_id never changes.
SealedImmutable ==
    \A b \in buckets :
        b.sealed_at # NONE =>
            \E b2 \in buckets' :
                /\ b2.start = b.start
                /\ b2.end = b.end
                /\ b2.gen = b.gen
                /\ b2.summary = b.summary
                /\ b2.sealed_at = b.sealed_at
                /\ (b.order_id # NO_ORDER => b2.order_id = b.order_id)

Immutability == [][SealedImmutable]_vars

OrderSym == Permutations(Orders)

=============================================================================
