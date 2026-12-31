# ADR-0017: Keep OAuth authorization requests separate from login sessions

Use one short-lived continuation per pending interaction.

**Status**: Accepted

**Area**: Cross-cutting

**Date**: 2026-12-31

## Context

An OAuth request can begin before login, span a session rotation and finish with
consent. Two tabs may ask for the same scopes at the same time. A dashboard
session can also come from impersonation, so its creation time cannot prove
that a user signed in after a request began.

## Decision

Let Reauth establish authentication time and methods, UserSession carry them,
OAuth2Grant record consent and Authlib decide which interactions remain.
Store the server's request start time in Redis for up to ten minutes, bound to
the original parameters and a browser secret during login, then to the current
session and a one-time form handle during consent.

## Consequences

- Consuming each continuation atomically prevents replay across tabs.
- Expired requests and lost Redis state require a new authorization request.
- Deploy the API before the web client and require handles once old forms drain.

## Alternatives considered

- A single marker on the user session cannot represent anonymous or parallel requests.
- A signed timestamp still needs server-side state to reject replay.

## References

- [Authlib authorization sessions](https://docs.authlib.org/en/latest/oauth2/authorization-server/authorization-session.html)
- [PolarAuthorizationSession](../server/polar/oauth2/authorization_session.py)
