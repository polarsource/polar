---
'@polar-sh/config': patch
---

The error for an unknown meter, benefit or custom field key now carries the key and the declared ones (`reference` and `known`), so the Polar CLI can point at it and suggest the closest match.
