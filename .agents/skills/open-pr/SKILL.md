---
name: open-pr
description: Open or update a draft GitHub pull request after Polar-specific review and cubic CLI review. Use only when the user invokes open-pr, /open-pr, or $open-pr by name. Do not use for a plain request to open a PR, or for a host Create PR button.
license: MIT
metadata:
  author: polar
  version: "1.0.0"
---

# Open PR

Open or update a **draft** pull request. Do not mark it ready for review.

This is not a bug hunt and not a security review. `/code-review`, `/security-review`,
and `/simplify` do those. Do not run Cursor `/review` here.

Address every review comment by default (Polar, cubic CLI, cubic GitHub, humans).
Fix, commit, push, rerun that step. Dispute only when the comment is factually wrong.

## 1. Preconditions

- Working tree committed. Branch pushed. `git fetch origin main`.
- Lint, type-check, and tests pass:
  - Backend: `cd server && just lint-fix && just typecheck && just test`
  - Frontend: `clients/AGENTS.md` (`pnpm lint`, `pnpm typecheck`, scoped tests)
- PR body: no PII, stats, or org information. Never include numbers from production (e.g. how many customers are affected). PRs are public.
- Title from the user, or from the diff as `type(scope): brief description`. `type` is
  `feat`, `fix`, `chore`, `docs` or `refactor`. `scope` is the module or folder the change
  is about, e.g. `fix(email): stop retrying emails Resend rejects as invalid`.
- Body: short and plain, so a new engineer understands it without knowing the code.
  No Postgres or library internals, file-by-file lists, test names or test counts.

```
# Summary

👇 LLM generated

<One line: what this PR does. Link the issue or Sentry issue if there is one.>

<A short paragraph: why it's needed. The problem, in plain words.>

## How

<A short paragraph on the approach and what the tests prove. Keep it general, not one
line per file.>

## Checklist
```

Copy the Checklist from `.github/pull_request_template.md`. Do not add What or Why headings.

Example:

```
# Summary

👇 LLM generated

Fix a crash in the Stripe `charge.succeeded` webhook when it arrives while a checkout is
still being confirmed. Fixes Sentry SERVER-5K8.

Confirming a checkout can create a new customer. If the webhook arrives before that is
saved, it waits for the checkout lock, but then sees the updated checkout with an old,
empty customer, and `assert checkout.customer is not None` fails.

## How

The webhook now locks the checkout with a plain query first, then loads it with its
related data in a second query, which sees the saved customer. A test reproduces the race
with two sessions: it failed before the fix and passes now.
```

If lint or tests fail, stop. Do not review or open a PR.

## 2. Polar code review

Read `.agents/skills/polar-code-review/SKILL.md` and follow it exactly.

Address every finding (🔴, 🟠, 🟡, 🧹). Then rerun this step.

## 3. Cubic CLI review

If `CUBIC_API_KEY` is unset, skip this step and say so. Do not fail closed.

Otherwise:

```bash
cubic review --base origin/main --json
```

Address every finding. If the diff changed, rerun step 2. Repeat until clean or
only disputed issues remain. Exit code 1 means work to do, not a skip.

## 4. Open the draft

Create or update a **draft** PR.

- GitHub CLI: `gh pr create --draft`, or update the existing PR
- Cursor cloud: `ManagePullRequest` with `draft: true`

After the PR exists, pull review comments and address them the same way.

## 5. Reply

Exactly this. Nothing else.

```
Done
<summary>
<summary>
PR link: <url>
```

`Failed` instead of `Done` if you stopped (lint, tests, or an unfixed comment).
Two-line summary of what shipped or why it failed. Omit the PR line only if no
PR exists.
