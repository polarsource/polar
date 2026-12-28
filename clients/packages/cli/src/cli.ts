import { BunRuntime, BunServices } from '@effect/platform-bun'
import {
  Cause,
  Console,
  Effect,
  Exit,
  Layer,
  Logger,
  Runtime,
  Stdio,
} from 'effect'
import { CliConfig, CliOutput, Command } from 'effect/cli'
import { FetchHttpClient } from 'effect/http'
import { builtIns, program } from '@/program'
import { formatter } from '@/utils/cli-output'
import { stdoutConsole } from '@/utils/console'
import { Environment as JsonEnvironment } from '@/utils/json'
import { isJsonFlag, reportedError } from '@/utils/errors'
import * as ApiRuntime from '@/api-runtime'
import { AgentSetup } from '@/services/agent-setup/service'
import { Auth } from '@/services/auth'
import { BillingConfig } from '@/services/billing-config/service'
import * as Credentials from '@/services/credentials'
import * as Deliveries from '@/services/deliveries'
import { CLIConfig } from '@/services/config'
import { Organizations } from '@/services/organizations'
import { OAuth } from '@/services/oauth'
import { Polar } from '@/services/polar'
import * as Telemetry from '@/services/telemetry'
import * as TokenHandoff from '@/services/token-handoff'
import { Trigger } from '@/services/trigger'
import { removeRetiredBinary } from '@/services/update'
import {
  checkForUpdate,
  dueNotice,
  recordNotice,
} from '@/services/update-check'
import { Updater } from '@/services/updater'
import * as ui from '@/utils/ui'
import { VERSION } from '@/version'

const cli = Command.run(program, {
  version: VERSION.replace(/^v/, ''),
})

const configLayer = CLIConfig.layer.pipe(Layer.provide(BunServices.layer))
const oauthLayer = OAuth.layer.pipe(Layer.provide(FetchHttpClient.layer))
const authLayer = Auth.layer.pipe(
  Layer.provide(Layer.mergeAll(Credentials.layer, oauthLayer, configLayer)),
)
const polarLayer = Polar.layer.pipe(Layer.provide(authLayer))
const billingConfigLayer = BillingConfig.layer.pipe(
  Layer.provide(
    Layer.mergeAll(BunServices.layer, authLayer, FetchHttpClient.layer),
  ),
)
const organizationsLayer = Organizations.layer.pipe(
  Layer.provide(Layer.mergeAll(authLayer, polarLayer, configLayer)),
)
const triggerLayer = Trigger.layer.pipe(
  Layer.provide(Layer.mergeAll(authLayer, FetchHttpClient.layer)),
)
const updaterLayer = Updater.layer.pipe(
  Layer.provide(Layer.mergeAll(BunServices.layer, FetchHttpClient.layer)),
)
const agentSetupLayer = AgentSetup.layer.pipe(
  Layer.provide(Layer.mergeAll(BunServices.layer, FetchHttpClient.layer)),
)
const telemetryLayer = Telemetry.Telemetry.layer.pipe(
  Layer.provide(Layer.mergeAll(BunServices.layer, Telemetry.detachedSender)),
)
const services = Layer.mergeAll(
  ApiRuntime.layer.pipe(
    Layer.provide(Layer.mergeAll(polarLayer, organizationsLayer)),
  ),
  agentSetupLayer,
  authLayer,
  billingConfigLayer,
  Deliveries.layer,
  polarLayer,
  organizationsLayer,
  triggerLayer,
  TokenHandoff.layer,
  updaterLayer,
  telemetryLayer,
  BunServices.layer,
  FetchHttpClient.layer,
  Layer.succeed(Console.Console, stdoutConsole),
  Layer.succeed(Logger.LogToStderr, true),
  Layer.succeed(JsonEnvironment, process.env),
  CliConfig.layer({ builtIns }),
  CliOutput.layer(formatter),
)

const reportError = (cause: Cause.Cause<unknown>) => {
  if (Cause.hasInterruptsOnly(cause)) return Effect.void
  const error = Cause.squash(cause)
  if (!Runtime.getErrorReported(error)) return Effect.void
  return Effect.gen(function* () {
    const args = yield* (yield* Stdio.Stdio).args
    yield* Effect.sync(() => {
      process.stderr.write(reportedError(args, error))
    })
    yield* Effect.logDebug(cause)
  })
}

const instrumented = Effect.gen(function* () {
  const args = yield* (yield* Stdio.Stdio).args
  const telemetry = yield* Telemetry.Telemetry
  const flags = Telemetry.flagNames(args)
  const startedAt = performance.now()
  return yield* cli.pipe(
    Effect.tapCause(reportError),
    Effect.onExit((exit) =>
      telemetry.record({
        command: Telemetry.commandPath(program, args),
        flags,
        ...Telemetry.outcomeOf(exit, flags),
        durationMs: performance.now() - startedAt,
      }),
    ),
  )
})

const announceUpdate = () => {
  const [, command] = Telemetry.commandPath(program, process.argv.slice(2))
  if (command === 'update' || isJsonFlag(process.argv)) return
  const latestVersion = dueNotice()
  if (latestVersion === undefined) return
  process.stderr.write(ui.updateNotice(VERSION, latestVersion))
  recordNotice()
}

if (process.argv[2] === Telemetry.SENDER_COMMAND) {
  Telemetry.sendFromStdin.pipe(
    Effect.provide(FetchHttpClient.layer),
    BunRuntime.runMain({ disableErrorReporting: true }),
  )
} else {
  removeRetiredBinary()
  Effect.runFork(checkForUpdate().pipe(Effect.provide(FetchHttpClient.layer)))
  instrumented.pipe(
    Effect.onExit((exit) =>
      Exit.hasInterrupts(exit) ? Effect.void : Effect.sync(announceUpdate),
    ),
    Effect.provide(services),
    BunRuntime.runMain({ disableErrorReporting: true }),
  )
}
