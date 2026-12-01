---
'@polar-sh/ingestion': patch
---

Works with `@polar-sh/sdk` 1.4.0, which moved event delivery from `polar.metering()` onto the client. Pass the client itself to `Ingestion()` and `PolarTraceExporter`, and flush it where you flushed the metering helper.

```typescript
import { Ingestion } from '@polar-sh/ingestion'
import { createPolar } from '@polar-sh/sdk/2026-10'

const polar = createPolar({ accessToken: process.env.POLAR_ACCESS_TOKEN! })

const ingestion = Ingestion(polar)

await polar.flush()
```

Passing the client needs `@polar-sh/sdk` 1.4.0 or later. Code that passes `{ accessToken }` keeps working on every SDK version from 1.3.1.
