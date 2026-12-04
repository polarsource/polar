---
'@polar-sh/config': patch
---

`event()` only accepts schemas whose input and output are both objects. A schema that transforms another type into an object, like `z.string().transform(...)`, is now a type error, because Polar stores event metadata as an object.
