---
'@polar-sh/cli': patch
---

When the API refuses a `polar config` command, the CLI now shows the reason the API gives, such as "You don't have permission to view custom fields", instead of "You do not have access to <organization>". When a scope is missing, the hint names the scopes the API says grant access. Before, it listed scopes guessed from the config file, which could be wrong.
