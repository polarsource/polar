---
'@polar-sh/cli': patch
---

`polar config validate --json` adds a `summary` to each entry: the same readable lines the terminal output shows, such as "prices (USD)  $9 → $19", so a script no longer has to parse the boxed text for them.
