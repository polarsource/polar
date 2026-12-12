import { homedir } from 'node:os'
import { Context, Effect, Fiber, FileSystem, Layer, Option } from 'effect'
import { HttpClient } from 'effect/http'
import { ChildProcessSpawner } from 'effect/process'
import type {
  AgentSetupError,
  Client,
  ClientStatus,
  SkillScope,
  SkillsStatus,
} from '@/schemas/AgentSetup'
import {
  configureCursorMcp,
  cursorSkillsDirectory,
  detectCursor,
} from '@/services/agent-setup/cursor'
import {
  type PluginClient,
  claude,
  codex,
  detectPlugin,
  installPlugin,
  latestVersion,
} from '@/services/agent-setup/plugins'
import {
  checkSkills,
  fetchSkills,
  skillsDirectory,
  writeSkills,
} from '@/services/agent-setup/skills'
import {
  type CallingAgent,
  detectCallingAgent,
} from '@/services/agent-setup/agents'
import { Environment } from '@/services/telemetry'
import { exec } from '@/services/updater'

export class AgentSetup extends Context.Service<
  AgentSetup,
  {
    readonly callingAgent: CallingAgent | undefined
    readonly detect: (
      clients: ReadonlyArray<Client>,
    ) => Effect.Effect<ReadonlyArray<ClientStatus>>
    readonly settle: (status: ClientStatus) => Effect.Effect<ClientStatus>
    readonly setUp: (
      status: ClientStatus,
    ) => Effect.Effect<string | undefined, AgentSetupError>
    readonly skills: (
      scope: SkillScope,
    ) => Effect.Effect<SkillsStatus, AgentSetupError>
    readonly installSkills: (
      scope: SkillScope,
    ) => Effect.Effect<SkillsStatus, AgentSetupError>
  }
>()('AgentSetup') {
  static readonly make = Effect.gen(function* () {
    const fs = yield* FileSystem.FileSystem
    const http = yield* HttpClient.HttpClient
    const spawner = yield* ChildProcessSpawner.ChildProcessSpawner
    const withServices = <A, E>(
      effect: Effect.Effect<
        A,
        E,
        | FileSystem.FileSystem
        | HttpClient.HttpClient
        | ChildProcessSpawner.ChildProcessSpawner
      >,
    ) =>
      effect.pipe(
        Effect.provideService(FileSystem.FileSystem, fs),
        Effect.provideService(HttpClient.HttpClient, http),
        Effect.provideService(ChildProcessSpawner.ChildProcessSpawner, spawner),
      )
    const env = yield* Environment
    const paths = { home: homedir(), cwd: process.cwd() }
    const cursorSkills = cursorSkillsDirectory(paths.home)
    const toolkit = yield* Effect.cached(fetchSkills)

    const skillsAt = (directory: string) =>
      Effect.gen(function* () {
        const skills = yield* toolkit
        const state = yield* checkSkills(directory, skills)
        return { directory, state, skills: skills.map(({ name }) => name) }
      }).pipe(withServices)

    const installSkillsAt = (directory: string) =>
      toolkit.pipe(
        Effect.flatMap((skills) => writeSkills(directory, skills)),
        Effect.andThen(skillsAt(directory)),
        withServices,
      )

    const scope = yield* Effect.scope
    const slow = new Map<Client, Fiber.Fiber<ClientStatus>>()

    const detectPluginClient = (plugin: PluginClient) =>
      Effect.gen(function* () {
        const fiber = yield* detectPlugin(
          plugin,
          exec,
          Bun.which(plugin.binary),
          latestVersion(plugin).pipe(withServices),
        ).pipe(withServices, Effect.forkIn(scope))
        const status = yield* Fiber.join(fiber).pipe(
          Effect.timeoutOption(PATIENCE),
        )
        if (Option.isSome(status)) return status.value
        slow.set(plugin.client, fiber)
        return {
          client: plugin.client,
          name: plugin.name,
          detected: true,
          installed: false,
          pending: true,
        } satisfies ClientStatus
      })

    const detectClient = (client: Client) => {
      const plugin = plugins[client]
      if (plugin) return detectPluginClient(plugin)
      return detectCursor(
        paths.home,
        Bun.which('cursor'),
        skillsAt(cursorSkills).pipe(
          Effect.map(({ state }) => state === 'current'),
          Effect.orElseSucceed(() => false),
        ),
      ).pipe(withServices)
    }

    return AgentSetup.of({
      callingAgent: detectCallingAgent(env),
      detect: (clients) =>
        Effect.forEach(clients, detectClient, {
          concurrency: 'unbounded',
        }).pipe(Effect.withSpan('AgentSetup.detect')),
      settle: (status) => {
        const fiber = slow.get(status.client)
        return fiber ? Fiber.join(fiber) : Effect.succeed(status)
      },
      setUp: Effect.fn('AgentSetup.setUp')(function* (status: ClientStatus) {
        const plugin = plugins[status.client]
        if (plugin) {
          return yield* installPlugin(plugin, exec, status.installed).pipe(
            withServices,
          )
        }
        return yield* configureCursorMcp(paths.home).pipe(
          Effect.andThen(installSkillsAt(cursorSkills)),
          withServices,
          Effect.as(undefined),
        )
      }),
      skills: (scope) =>
        skillsAt(skillsDirectory(scope, paths)).pipe(
          Effect.map((status) => ({ scope, ...status })),
          Effect.withSpan('AgentSetup.skills'),
        ),
      installSkills: (scope) =>
        installSkillsAt(skillsDirectory(scope, paths)).pipe(
          Effect.map((status) => ({ scope, ...status })),
          Effect.withSpan('AgentSetup.installSkills'),
        ),
    })
  })

  static readonly layer = Layer.effect(this, this.make)
}

const plugins: Partial<Record<Client, PluginClient>> = {
  'claude-code': claude,
  codex,
}

const PATIENCE = '15 seconds'
