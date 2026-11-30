---
'@polar-sh/cli': patch
---

`polar agent setup` no longer fails when an agent is slow to list its plugins, which happened with Codex while it refreshed its plugin catalog. Setup carries on with the other agents and waits for the slow one only when you choose to set it up. A failed setup now also reports which step failed and why in the anonymous usage event.
