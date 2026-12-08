---
'@polar-sh/config': minor
---

Benefits can be license keys, with `licenseKey('License key').prefix('ACME').activations(3)`. Chain `.expires(1, 'year')` and `.usageLimit(100)` to set an expiry and a usage limit. `generateConfig` writes existing license key benefits with `licenseKey()`.
