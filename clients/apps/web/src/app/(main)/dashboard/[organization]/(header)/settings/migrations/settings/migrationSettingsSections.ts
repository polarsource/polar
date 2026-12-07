import { ComponentType } from 'react'
import { ImportScopeSection } from './importScope/ImportScopeSection'
import { TaxAfterSwitchSection } from './TaxAfterSwitchSection'

export interface MigrationSettingsSection {
  key: string
  title: string
  description: string
  Component: ComponentType<{ migrationId: string }>
}

export const MIGRATION_SETTINGS_SECTIONS: MigrationSettingsSection[] = [
  {
    key: 'import-scope',
    title: 'What to import',
    description:
      'By default Polar imports only what your subscriptions need. Bring over your whole catalog to sell one-time products on Polar too.',
    Component: ImportScopeSection,
  },
  {
    key: 'tax',
    title: 'Tax after switch',
    description: "Applies to every subscription that hasn't switched yet.",
    Component: TaxAfterSwitchSection,
  },
]
