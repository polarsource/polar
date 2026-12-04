---
'@polar-sh/cli': minor
---

Add `polar config migrate` to move subscriptions on older catalog versions to the live catalog. It starts the migration and returns, and `polar config migrate --status` shows how far it is. `polar config publish` points to it when subscriptions are left behind.
