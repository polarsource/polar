import { Effect, Option, Schema } from 'effect'
import { Command, Flag } from 'effect/cli'
import {
  type CLIRelease,
  getLatestRelease,
  isNewerVersion,
} from '@/services/github-releases'
import { install, type InstallStep, UpdateError } from '@/services/update'
import {
  type Method,
  type PackageManager,
  Updater,
  methods,
} from '@/services/updater'
import { updateInstalled } from '@/commands/agent/setup'
import { SetupStep } from '@/schemas/AgentSetup'
import { output } from '@/utils/command'
import { type Progress, withProgress } from '@/utils/progress'
import { section } from '@/utils/sections'
import * as ui from '@/utils/ui'
import { VERSION } from '@/version'

const Outcome = Schema.Struct({
  method: Schema.Literals(methods),
  current: Schema.String,
  latest: Schema.String,
  updated: Schema.Boolean,
  agents: Schema.Array(SetupStep),
})
type Outcome = typeof Outcome.Type

const VERSION_ROW = 'Version'

const installing = (latestVersion: string): Record<InstallStep, string> => ({
  download: `downloading ${latestVersion}`,
  verify: 'verifying the checksum',
  extract: 'extracting',
  replace: 'replacing the binary',
})

export const downloadAndUpdate = (
  release: CLIRelease,
  latestVersion: string,
  binaryPath: string,
  progress: Progress,
) =>
  Effect.gen(function* () {
    const messages = installing(latestVersion)
    yield* install(release, binaryPath, (step) =>
      Effect.andThen(
        progress.clear,
        progress.start(VERSION_ROW, messages[step]),
      ),
    )
  })

const outcome = (
  method: Method,
  latest: string,
  updated: boolean,
): Omit<Outcome, 'agents'> => ({ method, current: VERSION, latest, updated })

const change = (latest: string) =>
  `${ui.dim(VERSION)} ${ui.dim('→')} ${ui.bold(ui.cyan(latest))}`

const current = ui.dim(`up to date · ${VERSION}`)

const updateBinary = (progress: Progress) =>
  Effect.gen(function* () {
    const binaryPath = yield* (yield* Updater).binary
    const release = yield* getLatestRelease
    if (!isNewerVersion(release.version, VERSION)) {
      yield* progress.finish(current)
      return outcome('binary', release.version, false)
    }
    yield* downloadAndUpdate(release, release.version, binaryPath, progress)
    yield* progress.finish(change(release.version))
    return outcome('binary', release.version, true)
  })

const updateWithPackageManager = (method: PackageManager, progress: Progress) =>
  Effect.gen(function* () {
    const updater = yield* Updater
    const latestVersion = yield* updater.latest
    if (!isNewerVersion(latestVersion, VERSION)) {
      yield* progress.finish(current)
      return outcome(method, latestVersion, false)
    }
    yield* progress.finish(
      `${change(latestVersion)} ${ui.dim(`· updating with ${method}`)}`,
    )
    yield* progress.close
    yield* updater.upgrade(method, latestVersion)
    return outcome(method, latestVersion, true)
  })

export const update = Command.make('update', {
  method: Flag.Literals('method', methods).pipe(
    Flag.optional,
    Flag.withDescription(
      'How the CLI was installed: binary (install.sh), npm, pnpm, bun, yarn or vp (Vite+). Detected when omitted',
    ),
  ),
  plugins: Flag.Boolean('plugins').pipe(
    Flag.withDefault(false),
    Flag.withDescription(
      'Also update the Polar plugins and skills already set up in your coding agents',
    ),
  ),
}).pipe(
  Command.withDescription(
    'Update the CLI to the latest release. With --plugins, also update the Polar plugins and skills in your coding agents',
  ),
  Command.withExamples([
    {
      command: 'polar update',
      description: 'Update to the latest version of the CLI',
    },
    {
      command: 'polar update --method npm',
      description: 'Update through npm instead of the detected install method',
    },
    {
      command: 'polar update --plugins',
      description:
        'Also update the Polar plugins and skills already set up in your coding agents',
    },
  ]),
  output({
    result: Outcome,
    run: ({ method, plugins }) =>
      withProgress(
        (progress) =>
          Effect.gen(function* () {
            const updater = yield* Updater
            const chosen = Option.getOrUndefined(method)
            if (chosen === undefined || chosen === 'binary') {
              yield* updater.binary
            }
            yield* progress.open('Polar CLI')
            yield* progress.start(VERSION_ROW, 'checking')
            const detected = chosen ?? (yield* updater.detect)
            if (!detected) {
              return yield* new UpdateError({
                message: `Could not detect how the CLI was installed. Pass --method with one of ${methods.join(', ')}.`,
              })
            }
            const release = yield* detected === 'binary'
              ? updateBinary(progress)
              : updateWithPackageManager(detected, progress)
            if (!plugins) return { ...release, agents: [] }
            yield* progress.open('Coding agents')
            return { ...release, agents: yield* updateInstalled(progress) }
          }),
        'columns',
      ),
    render: ({ agents }: Outcome) => [
      ...(agents.some((step) => step.outcome === 'updated')
        ? section(
            'Next',
            `${ui.INDENT}Restart your agent so it loads the update`,
          )
        : []),
      ui.blank,
    ],
  }),
)
