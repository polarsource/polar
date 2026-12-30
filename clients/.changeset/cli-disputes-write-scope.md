---
'@polar-sh/cli': patch
---

`polar auth login` now requests the `disputes:write` scope, so `polar disputes accept` works with a login session. If you are already signed in, run `polar auth login --new-session` to get the new scope.
