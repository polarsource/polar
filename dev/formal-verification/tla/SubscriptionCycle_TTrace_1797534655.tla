---- MODULE SubscriptionCycle_TTrace_1797534655 ----
EXTENDS Sequences, TLCExt, SubscriptionCycle_TEConstants, Toolbox, Naturals, TLC, SubscriptionCycle

_expression ==
    LET SubscriptionCycle_TEExpression == INSTANCE SubscriptionCycle_TEExpression
    IN SubscriptionCycle_TEExpression!expression
----

_trace ==
    LET SubscriptionCycle_TETrace == INSTANCE SubscriptionCycle_TETrace
    IN SubscriptionCycle_TETrace!trace
----

_inv ==
    ~(
        TLCGet("level") = Len(_TETrace)
        /\
        charges = (<<1, 2, 3>>)
        /\
        pc = ((w1 :> "idle" @@ w2 :> "idle"))
        /\
        redeliveries = (2)
        /\
        now = (3)
        /\
        available = (0)
        /\
        holds = ((w1 :> FALSE @@ w2 :> FALSE))
        /\
        locked = (FALSE)
        /\
        snapshot = ((w1 :> 0 @@ w2 :> 0))
        /\
        periodEnd = (4)
    )
----

_init ==
    /\ now = _TETrace[1].now
    /\ periodEnd = _TETrace[1].periodEnd
    /\ available = _TETrace[1].available
    /\ pc = _TETrace[1].pc
    /\ locked = _TETrace[1].locked
    /\ snapshot = _TETrace[1].snapshot
    /\ redeliveries = _TETrace[1].redeliveries
    /\ holds = _TETrace[1].holds
    /\ charges = _TETrace[1].charges
----

_next ==
    /\ \E i,j \in DOMAIN _TETrace:
        /\ \/ /\ j = i + 1
              /\ i = TLCGet("level")
        /\ now  = _TETrace[i].now
        /\ now' = _TETrace[j].now
        /\ periodEnd  = _TETrace[i].periodEnd
        /\ periodEnd' = _TETrace[j].periodEnd
        /\ available  = _TETrace[i].available
        /\ available' = _TETrace[j].available
        /\ pc  = _TETrace[i].pc
        /\ pc' = _TETrace[j].pc
        /\ locked  = _TETrace[i].locked
        /\ locked' = _TETrace[j].locked
        /\ snapshot  = _TETrace[i].snapshot
        /\ snapshot' = _TETrace[j].snapshot
        /\ redeliveries  = _TETrace[i].redeliveries
        /\ redeliveries' = _TETrace[j].redeliveries
        /\ holds  = _TETrace[i].holds
        /\ holds' = _TETrace[j].holds
        /\ charges  = _TETrace[i].charges
        /\ charges' = _TETrace[j].charges

\* Uncomment the ASSUME below to write the states of the error trace
\* to the given file in Json format. Note that you can pass any tuple
\* to `JsonSerialize`. For example, a sub-sequence of _TETrace.
    \* ASSUME
    \*     LET J == INSTANCE Json
    \*         IN J!JsonSerialize("SubscriptionCycle_TTrace_1797534655.json", _TETrace)

=============================================================================

 Note that you can extract this module `SubscriptionCycle_TEExpression`
  to a dedicated file to reuse `expression` (the module in the 
  dedicated `SubscriptionCycle_TEExpression.tla` file takes precedence 
  over the module `SubscriptionCycle_TEExpression` below).

---- MODULE SubscriptionCycle_TEExpression ----
EXTENDS Sequences, TLCExt, SubscriptionCycle_TEConstants, Toolbox, Naturals, TLC, SubscriptionCycle

expression == 
    [
        \* To hide variables of the `SubscriptionCycle` spec from the error trace,
        \* remove the variables below.  The trace will be written in the order
        \* of the fields of this record.
        now |-> now
        ,periodEnd |-> periodEnd
        ,available |-> available
        ,pc |-> pc
        ,locked |-> locked
        ,snapshot |-> snapshot
        ,redeliveries |-> redeliveries
        ,holds |-> holds
        ,charges |-> charges
        
        \* Put additional constant-, state-, and action-level expressions here:
        \* ,_stateNumber |-> _TEPosition
        \* ,_nowUnchanged |-> now = now'
        
        \* Format the `now` variable as Json value.
        \* ,_nowJson |->
        \*     LET J == INSTANCE Json
        \*     IN J!ToJson(now)
        
        \* Lastly, you may build expressions over arbitrary sets of states by
        \* leveraging the _TETrace operator.  For example, this is how to
        \* count the number of times a spec variable changed up to the current
        \* state in the trace.
        \* ,_nowModCount |->
        \*     LET F[s \in DOMAIN _TETrace] ==
        \*         IF s = 1 THEN 0
        \*         ELSE IF _TETrace[s].now # _TETrace[s-1].now
        \*             THEN 1 + F[s-1] ELSE F[s-1]
        \*     IN F[_TEPosition - 1]
    ]

=============================================================================



Parsing and semantic processing can take forever if the trace below is long.
 In this case, it is advised to uncomment the module below to deserialize the
 trace from a generated binary file.

\*
\*---- MODULE SubscriptionCycle_TETrace ----
\*EXTENDS IOUtils, SubscriptionCycle_TEConstants, TLC, SubscriptionCycle
\*
\*trace == IODeserialize("SubscriptionCycle_TTrace_1797534655.bin", TRUE)
\*
\*=============================================================================
\*

---- MODULE SubscriptionCycle_TETrace ----
EXTENDS SubscriptionCycle_TEConstants, TLC, SubscriptionCycle

trace == 
    <<
    ([charges |-> <<>>,pc |-> (w1 :> "idle" @@ w2 :> "idle"),redeliveries |-> 0,now |-> 0,available |-> 0,holds |-> (w1 :> FALSE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 1]),
    ([charges |-> <<>>,pc |-> (w1 :> "idle" @@ w2 :> "idle"),redeliveries |-> 0,now |-> 1,available |-> 0,holds |-> (w1 :> FALSE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 1]),
    ([charges |-> <<>>,pc |-> (w1 :> "idle" @@ w2 :> "idle"),redeliveries |-> 0,now |-> 2,available |-> 0,holds |-> (w1 :> FALSE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 1]),
    ([charges |-> <<>>,pc |-> (w1 :> "idle" @@ w2 :> "idle"),redeliveries |-> 0,now |-> 3,available |-> 0,holds |-> (w1 :> FALSE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 1]),
    ([charges |-> <<>>,pc |-> (w1 :> "idle" @@ w2 :> "idle"),redeliveries |-> 0,now |-> 3,available |-> 1,holds |-> (w1 :> FALSE @@ w2 :> FALSE),locked |-> TRUE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 1]),
    ([charges |-> <<>>,pc |-> (w1 :> "locked" @@ w2 :> "idle"),redeliveries |-> 0,now |-> 3,available |-> 0,holds |-> (w1 :> TRUE @@ w2 :> FALSE),locked |-> TRUE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 1]),
    ([charges |-> <<1>>,pc |-> (w1 :> "done" @@ w2 :> "idle"),redeliveries |-> 0,now |-> 3,available |-> 0,holds |-> (w1 :> TRUE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 2]),
    ([charges |-> <<1>>,pc |-> (w1 :> "idle" @@ w2 :> "idle"),redeliveries |-> 1,now |-> 3,available |-> 1,holds |-> (w1 :> FALSE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 2]),
    ([charges |-> <<1>>,pc |-> (w1 :> "locked" @@ w2 :> "idle"),redeliveries |-> 1,now |-> 3,available |-> 0,holds |-> (w1 :> TRUE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 2]),
    ([charges |-> <<1, 2>>,pc |-> (w1 :> "done" @@ w2 :> "idle"),redeliveries |-> 1,now |-> 3,available |-> 0,holds |-> (w1 :> TRUE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 3]),
    ([charges |-> <<1, 2>>,pc |-> (w1 :> "idle" @@ w2 :> "idle"),redeliveries |-> 2,now |-> 3,available |-> 1,holds |-> (w1 :> FALSE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 3]),
    ([charges |-> <<1, 2>>,pc |-> (w1 :> "locked" @@ w2 :> "idle"),redeliveries |-> 2,now |-> 3,available |-> 0,holds |-> (w1 :> TRUE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 3]),
    ([charges |-> <<1, 2, 3>>,pc |-> (w1 :> "done" @@ w2 :> "idle"),redeliveries |-> 2,now |-> 3,available |-> 0,holds |-> (w1 :> TRUE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 4]),
    ([charges |-> <<1, 2, 3>>,pc |-> (w1 :> "idle" @@ w2 :> "idle"),redeliveries |-> 2,now |-> 3,available |-> 0,holds |-> (w1 :> FALSE @@ w2 :> FALSE),locked |-> FALSE,snapshot |-> (w1 :> 0 @@ w2 :> 0),periodEnd |-> 4])
    >>
----


=============================================================================

---- MODULE SubscriptionCycle_TEConstants ----
EXTENDS SubscriptionCycle

CONSTANTS w1, w2

=============================================================================

---- CONFIG SubscriptionCycle_TTrace_1797534655 ----
CONSTANTS
    Workers = { w1 , w2 }
    MaxTime = 3
    MaxRedeliveries = 2
    ForUpdate = TRUE
    DueCheck = TRUE
    w1 = w1
    w2 = w2

INVARIANT
    _inv

CHECK_DEADLOCK
    \* CHECK_DEADLOCK off because of PROPERTY or INVARIANT above.
    FALSE

INIT
    _init

NEXT
    _next

CONSTANT
    _TETrace <- _trace

ALIAS
    _expression
=============================================================================
\* Generated on Thu Dec 17 19:10:56 UTC 2026