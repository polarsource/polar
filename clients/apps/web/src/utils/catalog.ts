import { schemas } from '@polar-sh/client'

export const hasCatalogVersioning = (organization: schemas['Organization']) =>
  !!organization.feature_settings?.config_as_code_enabled ||
  !!organization.feature_settings?.catalog_versioning_enabled
