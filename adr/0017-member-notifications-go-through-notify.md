# ADR-0017: Member notifications go through notify()

Use `notify()` to send a notification to the members of an organization.

**Status**: Accepted

**Area**: Backend

**Date**: 2026-12-23

## Context

The old notification system only handled seven types, and email and push shared one setting. For
everything else, we called `enqueue_email_template` directly. We ended up with eleven emails that
each had their own code to find recipients. Most of them ignored member preferences, and none of
them appeared in the dashboard.

## Decision

Notify organization members with `notifications_service.notify()`. Pass it the organization, a
payload and a deduplication key. The notifications module finds the recipients and sends the emails
and pushes. **Don't call `enqueue_email_template` directly to notify members.**

You can still call it directly for:

- emails to one person, like login codes, invites and personal access token leaks
- emails to customers
- Polar's own billing emails

## Consequences

- To add a notification, add an entry to the catalog and an email template. The entry sets the
  permission a member needs to receive it, the default channels, and the channels members can't
  turn off.
- `notify()` ignores a second call with the same deduplication key once the first one has been
  sent. Use the order ID for a sale. For something that can happen several times, like a dispute
  status change, add the date of the change to the key, otherwise members only get the first one.
- If a worker crashes while sending, the task runs again and some members may get the same email or
  push twice. We accept this because losing a dispute email is worse.
- Sending now uses an extra table and extra background tasks, so notifications go out shortly after
  the transaction commits.

## Alternatives considered

- **Keep sending emails directly**: every new email needs its own code for roles, preferences and
  deduplication.
- **Create one notification per member in the caller's transaction**: this avoids the new table,
  but it slows down every order and dispute.

## References

- `server/polar/notifications/`
- [ADR-0003](0003-request-scoped-unit-of-work.md): `notify()` saves the event in the caller's
  transaction.
- `server/AGENTS.md`, "Conventions (enforced in review)"
