import { Effect, FileSystem, Option } from 'effect'
import { Argument, Command, Flag } from 'effect/cli'
import {
  chooseFormat,
  detectAgents,
  projectDirectory,
} from '@/commands/config/init/detect'
import { installPackage } from '@/commands/config/init/install'
import { nextSteps, renderInit, RERUN } from '@/commands/config/init/report'
import {
  BillingConfigError,
  FORMATS,
  InitOutput,
  type InitKept,
  type InitRequired,
  type InitWritten,
} from '@/schemas/BillingConfig'
import { AuthError } from '@/schemas/Auth'
import { Auth } from '@/services/auth'
import { AgentSetup } from '@/services/agent-setup/service'
import { BillingConfig } from '@/services/billing-config/service'
import { Organizations } from '@/services/organizations'
import { nameResources, parseExternalIds } from '@/utils/billing-config/name'
import { banner } from '@/utils/logo'
import { interactive } from '@/utils/prompt'
import { target } from '@/utils/billing-config/review'
import { output } from '@/utils/command'
import { confirm as confirmFlag, org } from '@/utils/flags'
import { Output } from '@/utils/output'
import { withProgress } from '@/utils/progress'
import { initUsage } from '@/utils/billing-config/usage'
import * as ui from '@/utils/ui'

const file = Argument.String('file').pipe(
  Argument.withDescription(
    'Where to write the config. Defaults to polar.config.ts at the root of a JavaScript or TypeScript project, polar.config.json otherwise',
  ),
  Argument.optional,
)

const format = Flag.Literals('format', FORMATS).pipe(
  Flag.optional,
  Flag.withDescription(
    'Write TypeScript (ts) or JSON (json). Detected from your project when omitted: ts with a package.json. In a terminal you confirm it, or choose when there is none. Outside a terminal it writes json when there is none',
  ),
)

const skipInstall = Flag.Boolean('skip-install').pipe(
  Flag.withDefault(false),
  Flag.withDescription(
    'Do not install the package a TypeScript config imports, @polar-sh/config',
  ),
)

const acceptSuggestions = confirmFlag.pipe(
  Flag.withDescription(
    'Use the suggested external IDs for meters, benefits and products that have none, without asking',
  ),
)

const externalIds = Flag.atLeast(
  Flag.String('external-id').pipe(
    Flag.withDescription(
      'Give the resource with this ID this external ID, as <id>=<external ID>. Repeat it for each resource. Without a terminal, every resource without an external ID needs one, unless you pass --confirm',
    ),
  ),
  0,
)

const requireSession = Effect.gen(function* () {
  const auth = yield* Auth
  if ((yield* auth.override) || (yield* auth.environments).length > 0) return
  return yield* new AuthError({
    message: 'Not logged in. Run polar auth login first.',
  })
})

export const init = Command.make('init', {
  file,
  org,
  format,
  skipInstall,
  confirm: acceptSuggestions,
  externalIds,
}).pipe(
  Command.withDescription(
    "Create a billing config file from your organization's meters, benefits and products, and show what to do next",
  ),
  Command.withExamples([
    {
      command: 'polar config init',
      description:
        'Write a config for the active organization at the root of your project',
    },
    {
      command: 'polar config init --org acme --format json',
      description: 'Write a JSON config for another organization',
    },
    {
      command: 'polar config init --json --confirm',
      description:
        'Use the suggested external IDs for existing resources that have none, for scripts and agents',
    },
    {
      command: 'polar config init --json --external-id <id>=pro',
      description:
        'Choose the external ID of an existing resource; init --json lists the IDs that need one',
    },
    {
      command: 'polar config init billing/polar.config.ts --json',
      description:
        'Write to a specific path and print the result as JSON, for scripts and agents',
    },
  ]),
  output({
    result: InitOutput,
    run: ({ file, org, format, skipInstall, confirm, externalIds }, { say }) =>
      Effect.gen(function* () {
        const billing = yield* BillingConfig
        const fs = yield* FileSystem.FileSystem
        const { json } = yield* Output
        const setup = yield* AgentSetup
        const caller = setup.callingAgent?.name
        const prompt = !json && caller === undefined && (yield* interactive)
        const given = yield* parseExternalIds(externalIds)
        yield* say([
          ui.blank,
          ...banner([
            ui.bold('polar config init'),
            ui.dim('Set up a billing config for your organization'),
          ]),
          ui.blank,
        ])
        return yield* withProgress((progress) =>
          Effect.gen(function* () {
            yield* progress.start('Resolving organization')
            yield* requireSession
            const organization = yield* (yield* Organizations).resolve(
              Option.getOrUndefined(org),
            )
            yield* progress.finish(target(organization))
            const path = Option.getOrUndefined(file)
            const directory =
              path === undefined ? yield* projectDirectory(fs) : process.cwd()
            const chosen = yield* chooseFormat(
              fs,
              directory,
              { file: path, format: Option.getOrUndefined(format) },
              prompt,
              progress,
            )
            const selected = yield* (yield* Organizations).selected.pipe(
              Effect.orElseSucceed(() => undefined),
            )
            const active =
              selected?.id === organization.id &&
              selected.environment === organization.environment
            yield* progress.start('Reading your catalog')
            const outcome = yield* billing
              .init(
                organization,
                {
                  directory,
                  file: path,
                  format: chosen,
                  org: active ? undefined : organization.id,
                },
                nameResources({ prompt, confirm, given }, progress, say),
              )
              .pipe(
                Effect.map((prepared) => ({ prepared })),
                Effect.catchTag('ExternalIdsRequired', ({ proposed }) =>
                  Effect.succeed({ proposed }),
                ),
              )
            if ('proposed' in outcome) {
              return {
                status: 'external_ids_required',
                organization,
                external_ids: outcome.proposed,
                next: RERUN,
              } satisfies InitRequired
            }
            const { prepared } = outcome
            yield* progress.finish(prepared.file)
            const install = yield* installPackage(
              billing.install,
              prepared.install,
              prepared.installDirectory ?? directory,
              prompt,
              skipInstall,
              progress,
              say,
            )
            yield* progress.start('Detecting who is running this')
            const agents =
              caller === undefined ? yield* detectAgents(setup) : undefined
            yield* progress.finish(
              caller === undefined ? 'A human' : `An agent, ${caller}`,
            )
            const live = yield* billing.catalogs(organization).pipe(
              Effect.map((catalogs) => catalogs.live),
              Effect.option,
              Effect.map(Option.getOrUndefined),
            )
            const shared = {
              file: prepared.file,
              format: prepared.format,
              skipped: prepared.skipped,
              enabled: true as const,
              already_enabled: prepared.already_enabled,
              ...(live === undefined ? {} : { live }),
              ...(install ? { install } : {}),
              ...(active ? {} : { org: organization.id }),
              ...(caller ? { caller } : {}),
              ...(agents ? { agents } : {}),
              organization,
            }
            const result =
              prepared.status === 'kept'
                ? {
                    status: prepared.status,
                    ...shared,
                    drafted: prepared.drafted,
                  }
                : {
                    status: prepared.status,
                    ...shared,
                    imported: prepared.imported,
                    keyed: prepared.keyed,
                  }
            return {
              ...result,
              next: nextSteps(result),
            } satisfies InitWritten | InitKept
          }),
        )
      }),
    render: renderInit,
    failed: (result) =>
      result.status === 'external_ids_required'
        ? new BillingConfigError({
            message: 'Nothing was written: some resources need an external ID',
            hint: 'Pass --confirm to use the suggestions, or --external-id <id>=<external ID> for each.',
          })
        : undefined,
    telemetry: initUsage,
  }),
)
