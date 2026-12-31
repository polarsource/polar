# ADR-0017: Verify critical state machines with trace-validated TLA+ specs

The idea is to introduce specification of certain behaviours to ensure that there are no easily findable bugs in our code. We will use TLA+ to model and document
the specification of the code, under `server/specs/`, and require every specification to be coupled to the real implementation via trace validation. The latter will
help us avoid the specification from drifting from the actual code.

**Status**: Draft

**Area**: Backend

**Date**: 2026-12-23

## Context

Polar's billing and metering systems coordinate asynchronous workers, state in Postgres, Redis caches, external webhooks. We cover this with local unit tests, integration tests over multiple modules and some end-to-end tests. However it's easy to miss the interleaving and edge cases in multiple seams that causes things to break down. This could be things such as concurrent sealing of reducer buckets, clock skew, and out-of-order task execution or event ingestion. These things could lead to double billing or lost usage. Formal specification has the ability to catch those interleavings exhaustively.

Some of the bugs found when starting to model the code:

**Reducer (`ReducerBilling.tla`)**
- [#18543](https://github.com/polarsource/polar/pull/18543) — `fix(reducer): recompute all unsynced bucket generations before sealing`
- [#18544](https://github.com/polarsource/polar/pull/18544) — `fix(reducer): keep closed-slot ingested_at and sealed_at watermarks ordered`

**Billing Cycles (`BillingCycle.tla`)**
- [#18623](https://github.com/polarsource/polar/pull/18623) — `billing: Prevent subscriptions from getting stuck in past_due`
- [#18624](https://github.com/polarsource/polar/pull/18624) — `subscriptions: Prevent renewal after revoke`

**Outpost (`OutpostUsage.tla`)**
- [#18637](https://github.com/polarsource/polar/pull/18637) — `fix(outpost): keep cold_until at contiguous synced watermark`
- [#18638](https://github.com/polarsource/polar/pull/18638) — `fix(outpost): keep hot-acked events pending until snapshot confirms`
- [#18640](https://github.com/polarsource/polar/pull/18640) — `fix(outpost): record snapshot-confirmed ids in settled`
- [#18641](https://github.com/polarsource/polar/pull/18641) — `fix(outpost): confirm all sealed buckets in one multi-bucket request`
- [#18642](https://github.com/polarsource/polar/pull/18642) — `fix(outpost): guard and apply snapshot confirmation atomically in redis`

## Decision

**Use TLA+ with TLC in `server/specs/` for critical concurrent state machines, and pair every spec checked in CI with a trace-validation test against the real implementation.**

- **When to write one:** Protocols where concurrency, retries, or ordering bugs move money incorrectly or corrupt billing state (e.g. reducer bucketing, billing cycles, distributed usage caches). Essentially if the code is high-stakes and difficult to reason about, you should write a TLA+ specification. You should not write TLA+ specs for CRUD, validation, or pure functions (You can use Hypothesis property tests for pure logic instead).
- **Coupling to code:** A spec only enters CI once a stateful test (e.g. Hypothesis against Postgres) dumps real execution traces and TLC confirms those traces refine the spec (`just specs-trace`).
- **Expected failures:** Documented assumption boundaries live under `scenarios/` and are checked with `--expect-fail` so invariants cannot be silently weakened.

## Consequences

- PRs touching a modeled subsystem (`polar/reducer/`, `polar/billing_entry/`) run both exhaustive model checking (`just specs`) and code-to-spec trace validation (`just specs-trace`) in CI.
- When `Specs / trace-validation` fails, either the change introduced a bug or it intentionally changed the protocol — update the `.tla` spec and re-verify both `just specs` and `just specs-trace` in the same PR.
- We accept maintaining a small TLA+ model alongside the highest-risk state machines in exchange for exhaustive interleaving coverage that unit tests cannot provide.

## Alternatives considered

- **Standalone TLA+ specs without trace validation:** Without the trace validation we can't ensure that the specification doesn't drift from the Python code.
- **Theorem proving (Lean / Coq):** Essentially theorem proving could be an alternative, but they become more complicated and difficult to maintain.TLC gives automated finite-model counterexamples in seconds.

## References

- Runner & index: `server/specs/README.md`, `server/specs/run.sh`
- First modeled subsystem: `server/specs/reducer_billing/ReducerBilling.tla` and `server/tests/reducer/test_state_machine.py`
- CI workflow: `.github/workflows/specs.yaml`
