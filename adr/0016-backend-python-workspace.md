# ADR-0016: Extract backend libraries into a uv workspace

**Status**: Accepted

**Area**: Backend

**Date**: 2026-12-02

## Context

Currency formatting and validation depend on Babel and can be tested independently of
the application. Keeping their tests inside the server suite made them load application
fixtures. The application still needs to use the same currency code in development and
in its production images.

## Decision

Place extracted Python libraries under `server/packages/` as members of the backend's
uv workspace. Each member declares its runtime dependencies, owns its tests, and is
imported directly by its consumers.

## Consequences

The application and libraries share one lockfile and must agree on compatible dependency
versions. A member can run its tests in isolation. Workspace tooling checks extracted
packages with ty while the application continues to use mypy.
