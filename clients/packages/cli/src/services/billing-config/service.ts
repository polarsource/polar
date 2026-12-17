import { Context, Effect, FileSystem, Layer } from 'effect'
import type { ActiveOrganization, AuthError } from '@/schemas/Auth'
import type {
  ApplyResult,
  BillingConfigError,
  Catalog,
  Catalogs,
  LoadedConfig,
  Migration,
  MigrationPreview,
  MigrationReview,
  Migrations,
  PlanResult,
  PruneEntry,
} from '@/schemas/BillingConfig'
import type { CatalogOptions } from '@/services/billing-config/api'
import { apply } from '@/services/billing-config/apply'
import { disable } from '@/services/billing-config/disable'
import {
  type Generated,
  type GenerateOptions,
  write,
} from '@/services/billing-config/generate/write'
import {
  init,
  type InitTarget,
  type NameResources,
  type Prepared,
} from '@/services/billing-config/init'
import { loader } from '@/services/billing-config/load'
import {
  migrate,
  migrations,
  previewMigration,
  reviewMigration,
} from '@/services/billing-config/migrate'
import { plan } from '@/services/billing-config/plan'
import { deprecations, prune } from '@/services/billing-config/prune'
import { catalogs, publish } from '@/services/billing-config/publish'
import {
  type ApproveReset,
  type ResetResult,
  reset,
} from '@/services/billing-config/reset'
import { authenticatedClient } from '@/services/client'
import { type Ran, run } from '@/utils/run'

export type {
  InitTarget,
  NameResources,
  Prepared,
} from '@/services/billing-config/init'
export type { ResetPending, ResetResult } from '@/services/billing-config/reset'
export { findDefaultConfig } from '@/services/billing-config/init'
export {
  languageFor,
  LANGUAGES,
  MANIFESTS,
  projectRoot,
  projectsAt,
} from '@/services/billing-config/languages'
export {
  GENERATED_LANGUAGES,
  GENERATORS,
} from '@/services/billing-config/generate'
export { output, type Ran, type Run } from '@/utils/run'

export class BillingConfig extends Context.Service<
  BillingConfig,
  {
    load: (file?: string) => Effect.Effect<LoadedConfig, BillingConfigError>
    plan: (
      config: LoadedConfig,
      organization: ActiveOrganization,
      options?: CatalogOptions,
    ) => Effect.Effect<PlanResult, AuthError | BillingConfigError>
    apply: (
      config: LoadedConfig,
      organization: ActiveOrganization,
      options?: CatalogOptions,
    ) => Effect.Effect<ApplyResult, AuthError | BillingConfigError>
    init: <E, R>(
      organization: ActiveOrganization,
      target: InitTarget,
      name: NameResources<E, R>,
    ) => Effect.Effect<Prepared, AuthError | BillingConfigError | E, R>
    install: (
      command: ReadonlyArray<string>,
      directory: string,
    ) => Effect.Effect<Ran>
    deprecations: (
      config: LoadedConfig,
      organization: ActiveOrganization,
    ) => Effect.Effect<
      ReadonlyArray<PruneEntry>,
      AuthError | BillingConfigError
    >
    prune: (
      config: LoadedConfig,
      entries: ReadonlyArray<PruneEntry>,
    ) => Effect.Effect<void, BillingConfigError>
    catalogs: (
      organization: ActiveOrganization,
    ) => Effect.Effect<Catalogs, AuthError | BillingConfigError>
    publish: (
      organization: ActiveOrganization,
      draft: Catalog,
      name?: string,
    ) => Effect.Effect<Catalog, AuthError | BillingConfigError>
    previewMigration: (
      organization: ActiveOrganization,
      customerIds: ReadonlyArray<string>,
    ) => Effect.Effect<MigrationPreview, AuthError | BillingConfigError>
    reviewMigration: (
      organization: ActiveOrganization,
      customerIds: ReadonlyArray<string>,
    ) => Effect.Effect<MigrationReview, AuthError | BillingConfigError>
    migrate: (
      organization: ActiveOrganization,
      customerIds: ReadonlyArray<string>,
    ) => Effect.Effect<Migration, AuthError | BillingConfigError>
    migrations: (
      organization: ActiveOrganization,
      limit: number,
    ) => Effect.Effect<Migrations, AuthError | BillingConfigError>
    disable: (
      organization: ActiveOrganization,
    ) => Effect.Effect<void, AuthError | BillingConfigError>
    reset: <E, R>(
      organization: ActiveOrganization,
      file: string | undefined,
      approve: ApproveReset<E, R>,
    ) => Effect.Effect<ResetResult, AuthError | BillingConfigError | E, R>
    generate: (
      config: LoadedConfig,
      options: GenerateOptions,
    ) => Effect.Effect<Generated, BillingConfigError>
  }
>()('BillingConfig') {
  static readonly make = Effect.gen(function* () {
    const fs = yield* FileSystem.FileSystem
    const clients = {
      sandbox: yield* authenticatedClient('sandbox'),
      production: yield* authenticatedClient('production'),
      local: yield* authenticatedClient('local'),
    }
    const load = loader(fs)
    return BillingConfig.of({
      load,
      plan: plan(clients),
      apply: apply(clients),
      init: init(fs, clients),
      install: run,
      deprecations: deprecations(clients),
      prune: prune(fs, load),
      catalogs: catalogs(clients),
      publish: publish(clients),
      previewMigration: previewMigration(clients),
      reviewMigration: reviewMigration(clients),
      migrate: migrate(clients),
      migrations: migrations(clients),
      disable: disable(clients),
      reset: reset(fs, clients),
      generate: write(fs),
    })
  })

  static readonly layer = Layer.effect(this, this.make)
}
