------------------------ MODULE TraceReducerBilling ------------------------
(*
  Trace refinement validator for ReducerBilling.

  Checks that recorded state traces produced by running Polar's real
  Postgres + Redis implementation (tests/reducer/test_state_machine.py)
  are valid behaviors of ReducerBilling!Spec:
    1. Every trace starts in a state satisfying ReducerBilling!Init.
    2. Every consecutive pair (trace[i], trace[i+1]) satisfies
       ReducerBilling!Next (or stuttering UNCHANGED vars).
    3. Every state satisfies ReducerBilling!Safety and every step satisfies
       ReducerBilling!Immutability.
    4. Every trace reaches its final state; any step where the implementation
       diverges from ReducerBilling!Next fails TraceStep and triggers a TLC
       deadlock naming the exact traceNum and traceIdx.
*)

EXTENDS ReducerBilling, TraceData

VARIABLES traceNum, traceIdx

traceVars == <<traceNum, traceIdx, now, wallSeq, nextEventId, events, pendingIngest, syncedSlots, buckets, orders>>

MatchState(st) ==
    /\ now = st.now
    /\ wallSeq = st.wallSeq
    /\ nextEventId = st.nextEventId
    /\ events = st.events
    /\ pendingIngest = st.pendingIngest
    /\ syncedSlots = st.syncedSlots
    /\ buckets = st.buckets
    /\ orders = st.orders

MatchNextState(st) ==
    /\ now' = st.now
    /\ wallSeq' = st.wallSeq
    /\ nextEventId' = st.nextEventId
    /\ events' = st.events
    /\ pendingIngest' = st.pendingIngest
    /\ syncedSlots' = st.syncedSlots
    /\ buckets' = st.buckets
    /\ orders' = st.orders

TraceInit ==
    /\ traceNum \in 1..Len(Traces)
    /\ traceIdx = 1
    /\ MatchState(Traces[traceNum][1])

TraceStep ==
    /\ traceIdx < Len(Traces[traceNum])
    /\ traceNum' = traceNum
    /\ traceIdx' = traceIdx + 1
    /\ MatchNextState(Traces[traceNum][traceIdx + 1])
    /\ (Next \/ UNCHANGED vars)

TraceDone ==
    /\ traceIdx = Len(Traces[traceNum])
    /\ UNCHANGED traceVars

TraceNext ==
    \/ TraceStep
    \/ TraceDone

TraceSpec == TraceInit /\ [][TraceNext]_traceVars

InitMatches == traceIdx = 1 => Init

=============================================================================
