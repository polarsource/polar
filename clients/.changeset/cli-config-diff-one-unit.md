---
'@polar-sh/cli': patch
---

`polar config validate` and `polar config draft` show both sides of a metered price change in the same unit, such as `$20 per 1,000 → $0.20 per 1,000`. Before, each side picked its own unit, so `$0.02 → $0.20 per 1,000` read like a price increase. A price per unit also reads `$0.02 per unit` instead of `$0.02 per units`.
