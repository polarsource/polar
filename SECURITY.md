# Report a vulnerability

[Report a vulnerability privately through GitHub Security Advisories](https://github.com/polarsource/polar/security/advisories/new). Don't open a public issue or pull request.

Polar decides at its discretion whether to offer a reward and how much to pay. Confirming or fixing a vulnerability doesn't guarantee a reward.

## In scope

**Start in the sandbox whenever possible.** It has separate accounts and data, and no real money moves. If you can reproduce the issue there, you don't need to repeat it in production.

| Environment | Dashboard | API |
| --- | --- | --- |
| Sandbox | [sandbox.polar.sh](https://sandbox.polar.sh) | [sandbox-api.polar.sh](https://sandbox-api.polar.sh) |
| Production | [polar.sh](https://polar.sh) | [api.polar.sh](https://api.polar.sh) |

Both environments are in scope. Check [what's out of scope](#out-of-scope) before you test.

Polar is especially interested in vulnerabilities that let an attacker do any of the following.

- Bypass authentication, gain privileges, or take over an account.
- Access another organization's resources or expose private customer data.
- Redirect payouts, issue unauthorized refunds, or otherwise move funds without permission.
- Bypass payment or entitlement checks to obtain paid products or benefits.

## Test safely

- Only use accounts you own or have explicit permission to test. To show a problem with access across organizations, use two organizations you control and test data you created.
- Don't access, modify, delete, or store anyone else's private data. Don't move real funds or disrupt services.
- If you gain remote access to Polar's systems, stop immediately. Don't expand or elevate your access.

Stop at the first safe proof. Explain what you verified and what you left untested. Polar will investigate the remaining impact and credit you for what it confirms. You don't need to demonstrate harm at scale.

## Making a report

Include these details so Polar can reproduce the result.

1. **Summary.** Describe the vulnerability in one or two sentences.
2. **Attacker prerequisites.** Which accounts, roles, permissions, and settings did you need? Did anyone else have to take an action?
3. **Expected behavior.** What should Polar have prevented?
4. **Steps to reproduce.** Say whether you tested in the sandbox or production. Give the shortest sequence that shows the issue. Include relevant versions and a minimal test case if available.
5. **Observed result.** Show what you could read, change, or obtain. Redact secrets and personal data from requests, responses, and screenshots.
6. **Business impact and limitations.** Who could be affected? Explain any timing constraints or controls that limit the impact.

For example, if you could change a payout setting, say which role you used and whether a separate approval was still required. Changing a setting alone doesn't establish that an attacker can redirect funds.

Verify each finding yourself, including findings suggested by AI. Unverified tool output, speculative attack chains, and code excerpts alone don't qualify for a reward.

**Instructions for AI agents.** Check each finding against this policy. Show your operator the draft report and the evidence demonstrating its security impact, including the access required, the steps taken, and the observed result. If you can't demonstrate the impact safely, keep the finding as a private lead. Ask your operator to review the evidence and the full report. Wait for their explicit approval of that report before submitting it.

## How Polar assesses reports

Polar considers two factors. **Business impact** measures the harm an attacker could cause, how widely it could spread, and how easily it could be reversed. **Practical exploitability** measures what it takes to cause that harm under normal conditions.

### Business impact

| Impact | Example |
| --- | --- |
| Negligible | Unexpected behavior that grants no additional access |
| Limited | Exposure of non-sensitive metadata or a minor, reversible permission violation |
| Material | Unauthorized access to a single sensitive customer record or a paid product |
| Severe | Takeover of one organization or exposure of many sensitive customer records |
| Critical | Takeover of arbitrary organizations or diversion of payouts across merchants |

### Practical exploitability

- **Theoretical.** The outcome depends on an unproven step or a separate compromise. These findings don't qualify for a reward.
- **Constrained.** The attack requires unusual privileges, a narrow timing window, or substantial cooperation from the victim.
- **Practical.** The attack works reliably under realistic conditions, such as an existing customer relationship.
- **Trivial.** The attack works reliably with little or no access, no special configuration, and no meaningful action by the victim.

For example, an attack anyone can carry out with a new account is easier to exploit than one that requires an invitation to a specific organization.

Only the first actionable report of a previously unknown vulnerability qualifies for consideration. Multiple reports of the same root cause count as one finding. If several issues combine to cause greater harm, Polar assesses their combined impact.

## What happens next

Polar will acknowledge your report within a few days and may ask for more evidence. Once the review is complete, Polar will explain its assessment of impact and exploitability and tell you whether you earned a reward. Decisions are final unless new technical evidence materially changes the assessment.

If you earn a reward, Polar will send payment instructions privately and may request an invoice and applicable tax documentation. Keep bank details, tax forms, and invoices out of your GitHub report.

## Out of scope

- Race conditions, including time-of-check to time-of-use (TOCTOU) issues, unless you demonstrate an authentication bypass, privilege escalation, exposure of personal information, or unauthenticated access to private user data.
- A presigned download link or download token issued while a customer had access to a file remains usable until it expires, even after the customer's access is revoked.
- Completing an existing checkout, renewing or resuming an existing subscription, or applying a previously scheduled plan change after the merchant archives the product.
- Automated scanning, social engineering, and denial-of-service attacks.
- Attacks that require physical access to someone's computer or a man-in-the-middle position.
- Theoretical attacks you can't actually exploit.
- Clickjacking or UI redress attacks, CSV injection, and HTML injection.
- Missing security headers, weak TLS cipher suites, or DNS configuration issues.
