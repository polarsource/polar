---
'@polar-sh/ingestion': patch
---

`@polar-sh/ingestion` no longer installs OpenTelemetry. `PolarTraceExporter` still works with the OpenTelemetry SDK you already have, and apps that don't use the exporter no longer get OpenTelemetry packages in their install.
