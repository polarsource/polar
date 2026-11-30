---
'@polar-sh/cli': patch
---

The "new version available" notice now appears after a command finishes instead of before it, and at most once a day. It stays quiet in CI, with `--json`, when output is piped, when a coding agent runs the CLI, during `polar update`, and for a release less than an hour old. Set `POLAR_NO_UPDATE_NOTIFIER=1` to turn it off.
