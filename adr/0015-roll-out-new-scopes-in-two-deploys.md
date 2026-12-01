# ADR-0015: Roll out new scopes in two deploys

Deploy support for reading a new scope everywhere before any issuer can grant it.

**Status**: Accepted

**Area**: Backend

**Date**: 2026-12-01

## Context

During a rolling deploy, newer instances can issue credentials that older instances still
have to read. Stored OAuth and API token scopes are parsed against the local `Scope` enum,
so an unknown value can cause authentication to return a 500. During the `catalogs:read`
rollout, authentication reported that it could not parse that scope, consistent with an
older instance reading a credential issued by a newer one.

## Decision

Roll out every new scope in two PRs and two deploys. In each environment, finish deploying
the first change to every process that reads scopes before enabling the second.

1. **Recognize.** Add the value to `Scope`. Keep it out of issued credentials, requestable
   scopes, and discovery metadata. Check implicit paths as well as explicit allowlists.
   OAuth supported scopes and claimed-agent grants are derived from `Scope`, and web
   sessions use `list(Scope)`, so adding an enum member alone can enable it.
2. **Enable.** Once all readers know the value, add it to the intended grant paths and
   expose it where callers can request it. Coordinate any new endpoint requirement so
   existing credentials retain access to existing operations during the rollout.

## Consequences

- The recognition PR must show that issuers and public scope lists still exclude the new
  scope. The enablement PR must link to the recognition PR and record that the production
  rollout has completed. Reviewers block enablement until both are verified.
- After issuance begins, roll back to a release that still recognizes the scope. Stopping
  issuance leaves previously issued credentials and persisted grants in circulation.

## Alternatives considered

- **Rely on tolerant parsing.** Ignoring unknown scopes in stored credentials can prevent a
  500, but a reader that ignores the new scope still cannot authorize operations that require
  it. Tolerant parsing can complement the rollout rule and must preserve strict validation
  of new scope requests.

## References

- [ADR-0005: Authorization is AuthSubject plus scopes](0005-auth-subject-and-scopes.md)
- `server/polar/auth/scope.py`, `server/polar/auth/service.py`
