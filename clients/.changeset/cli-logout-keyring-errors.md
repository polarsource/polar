---
'@polar-sh/cli': patch
---

`polar auth logout` no longer stops at the first session it cannot remove: it removes the others, then fails naming the one the OS keyring refused. Keyring errors now say which operation failed and include the keyring's own reason, instead of one generic "OS keyring unavailable or access denied" message.
