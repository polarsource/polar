---
'@polar-sh/checkout': minor
---

The package now ships only the embeds: `@polar-sh/checkout/embed`, `@polar-sh/checkout/payment-method` and `@polar-sh/checkout/react/payment-method`. The undocumented `/components`, `/hooks`, `/providers` and `/guards` entry points are removed; they held Polar's own checkout page and now live in the Polar web app. The Stripe peer dependencies are dropped, since the embeds never imported Stripe.
