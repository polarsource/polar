import { Effect, Option, Predicate } from 'effect'
import { Command, Flag, Prompt } from 'effect/cli'
import type { ActiveOrganization } from '@/schemas/Auth'
import {
  type AppliedEntry,
  BillingConfigError,
  type Catalog,
  type Catalogs,
  type LoadedConfig,
  type MigrationPreview,
  NO_CONFIG_FILE,
  PublishOutput,
} from '@/schemas/BillingConfig'
import { BillingConfig } from '@/services/billing-config/service'
import { Organizations } from '@/services/organizations'
import {
  draftedChanges,
  errors,
  next,
  nextOpen,
  target,
} from '@/utils/billing-config/review'
import { type Say, output } from '@/utils/command'
import { plural } from '@/utils/billing-config/problems'
import { formatTree } from '@/utils/billing-config/tree'
import { confirm as confirmed, configFile as file, org } from '@/utils/flags'
import { Output } from '@/utils/output'
import { withProgress } from '@/utils/progress'
import { interactive, keypress } from '@/utils/prompt'
import { publishUsage } from '@/utils/billing-config/usage'
import { section, sectionClose, sectionRows } from '@/utils/sections'
import * as ui from '@/utils/ui'

const name = Flag.String('name').pipe(
  Flag.optional,
  Flag.withDescription(
    'Name of the catalog version to publish. Defaults to the name of the draft, or v{n} if it has none',
  ),
)

const label = (catalog: Catalog | null, fallback: string) =>
  catalog === null ? ui.dim('none') : (catalog.name ?? ui.dim(fallback))

const summary = (organization: ActiveOrganization, { live, draft }: Catalogs) =>
  section(
    'Summary',
    ui.keyValue([
      ['Organization', organization.name],
      ['Environment', organization.environment],
      [
        'Catalog',
        `${label(live, 'unnamed')} ${ui.dim('→')} ${label(draft, 'draft')}`,
      ],
    ]),
  )

interface Drift {
  readonly config: LoadedConfig
  readonly entries: ReadonlyArray<AppliedEntry>
}

const report = (drift: Drift | null) =>
  drift === null || drift.entries.length === 0
    ? []
    : section(
        `Not in the draft ${ui.dim(drift.config.file)}`,
        formatTree(drift.config.input, drift.entries),
      )

const warning = ui.bold(ui.yellow('Warning:'))

const approve = (
  organization: ActiveOrganization,
  drift: Drift | null,
  json: boolean,
  confirmed: boolean,
  say: Say['say'],
) =>
  Effect.gen(function* () {
    if (confirmed) return
    if (json || !(yield* interactive)) {
      return yield* new BillingConfigError({
        message: `Confirmation needed to publish to ${target(organization)}`,
        hint: 'Pass --confirm to publish without asking.',
      })
    }
    yield* say(nextOpen())
    const accepted = yield* Prompt.run(
      keypress(
        [
          ...[
            ...(drift && drift.entries.length > 0
              ? [
                  `${ui.INDENT}${warning} ${drift.config.file} has changes that are not in the draft.`,
                  `${ui.INDENT}Run ${ui.command('polar config draft')} first to include them.`,
                  '',
                  `${ui.INDENT}Publishing makes the draft live for new checkouts.`,
                ]
              : [
                  `${ui.INDENT}${warning} Publishing makes the draft live for new checkouts.`,
                ]),
            '',
            `${ui.INDENT}${ui.green('y')} to publish  ${ui.red('n')} to cancel`,
          ].flatMap((line) => sectionRows(line)),
          sectionClose(),
        ].join('\n'),
      ),
    ).pipe(Effect.catch(() => say([ui.blank]).pipe(Effect.as(false))))
    if (!accepted) {
      return yield* new BillingConfigError({
        message: 'Publish cancelled, nothing changed',
      })
    }
  })

const outdated = (toMigrate: MigrationPreview) => {
  if (toMigrate.subscriptions_count > 0) {
    return `${plural(toMigrate.subscriptions_count, 'subscription')} on older versions`
  }
  if (toMigrate.customers_count > 0) {
    return `credits of ${plural(toMigrate.customers_count, 'customer')}`
  }
  return null
}

const migrateHint = (toMigrate: MigrationPreview | null) => {
  const what = toMigrate && outdated(toMigrate)
  return what
    ? next(
        `${ui.INDENT}Run ${ui.command('polar config migrate')} to move ${what}.`,
      )
    : []
}

const render = (
  organization: ActiveOrganization,
  { live }: Catalogs,
  published: boolean,
  toMigrate: MigrationPreview | null,
) =>
  published && live
    ? [
        ui.blank,
        ui.success(
          `${live.name ?? 'The draft'} is live for ${target(organization)}. Existing customers stay on their current versions.`,
        ),
        ...migrateHint(toMigrate),
        ui.blank,
      ]
    : [
        ui.blank,
        ui.success(`No draft to publish for ${target(organization)}`),
        ...next(
          `${ui.INDENT}Run ${ui.command('polar config draft')} to save product, benefit and meter changes to a draft.`,
        ),
        ui.blank,
      ]

export const publish = Command.make('publish', {
  file,
  org,
  confirmed,
  name,
}).pipe(
  Command.withDescription(
    "Make your organization's draft catalog live, so new checkouts sell its products, benefits and meters",
  ),
  Command.withExamples([
    {
      command: 'polar config publish',
      description:
        'Publish the draft after confirmation, warning about changes in polar.config.ts that the draft is missing',
    },
    {
      command: 'polar config publish --org acme',
      description: 'Publish the draft of another organization, by slug or ID',
    },
    {
      command: "polar config publish --name 'Spring launch'",
      description: 'Name the catalog version when publishing it',
    },
    {
      command: 'polar config draft --confirm && polar config publish --confirm',
      description: 'Save and publish in one go, for scripts and CI',
    },
  ]),
  output({
    result: PublishOutput,
    run: ({ file, org, confirmed, name }, { say }: Say) =>
      Effect.gen(function* () {
        const billing = yield* BillingConfig
        const { json } = yield* Output
        const { organization, catalogs, drift } = yield* withProgress(
          (progress) =>
            Effect.gen(function* () {
              yield* progress.open('Preflight')
              yield* progress.start('Checking')
              const organization = yield* (yield* Organizations).resolve(
                Option.getOrUndefined(org),
              )
              const catalogs = yield* billing.catalogs(organization)
              yield* progress.finish(
                catalogs.draft ? 'draft found' : 'no draft',
              )
              if (catalogs.draft === null) {
                yield* progress.close
                return { organization, catalogs, drift: null }
              }
              yield* progress.start('Comparing')
              const draft = catalogs.draft
              const drift = yield* billing
                .load(Option.getOrUndefined(file))
                .pipe(
                  Effect.flatMap((config) =>
                    billing
                      .plan(config, organization, { catalogId: draft.id })
                      .pipe(
                        Effect.flatMap((plan) =>
                          errors(plan.issues) > 0
                            ? new BillingConfigError({
                                message: `Could not compare ${config.file} with the draft, it has ${plural(errors(plan.issues), 'error')}`,
                                hint: `Run polar config validate to see them, then fix ${config.file}.`,
                              })
                            : Effect.succeed<Drift>({
                                config,
                                entries: draftedChanges(plan.entries),
                              }),
                        ),
                      ),
                  ),
                  Effect.tap(({ config, entries }) =>
                    progress.finish(
                      entries.length === 0
                        ? `${config.file} matches the draft`
                        : `${config.file} has ${plural(entries.length, 'change')} not in the draft`,
                    ),
                  ),
                  Effect.catchIf(
                    (error) =>
                      Predicate.isTagged(error, 'BillingConfigError') &&
                      error.message === NO_CONFIG_FILE &&
                      Option.isNone(file),
                    () =>
                      progress
                        .finish('skipped, no config file found')
                        .pipe(Effect.as(null)),
                  ),
                )
              yield* progress.close
              return { organization, catalogs, drift }
            }),
          'columns',
        )
        if (catalogs.draft === null) {
          return {
            organization,
            catalogs,
            published: false,
            drift,
            toMigrate: null,
          }
        }
        const rename = Option.getOrUndefined(name)
        const draft =
          rename === undefined
            ? catalogs.draft
            : { ...catalogs.draft, name: rename }
        yield* say([
          ...summary(organization, { ...catalogs, draft }),
          ...report(drift),
        ])
        yield* approve(organization, drift, json, confirmed, say)
        const live = yield* billing.publish(
          organization,
          catalogs.draft,
          rename,
        )
        const toMigrate = yield* billing
          .previewMigration(organization, [])
          .pipe(Effect.orElseSucceed(() => null))
        return {
          organization,
          catalogs: { live, draft: null },
          published: true,
          drift,
          toMigrate,
        }
      }),
    render: ({ organization, catalogs, published, toMigrate }) =>
      render(organization, catalogs, published, toMigrate),
    json: ({ organization, catalogs, published, drift, toMigrate }) => ({
      organization,
      ...catalogs,
      published,
      drift: drift?.entries ?? null,
      subscriptions_to_migrate: toMigrate?.subscriptions_count ?? null,
      customers_to_migrate: toMigrate?.customers_count ?? null,
    }),
    telemetry: publishUsage,
  }),
)
