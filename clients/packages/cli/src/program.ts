import { commands } from '@polar-sh/cli-commands'
import { Command, GlobalFlag } from 'effect/cli'
import { Help } from '@/utils/help'
import { Output } from '@/utils/output'
import { agent } from '@/commands/agent'
import { auth } from '@/commands/auth'
import { config } from '@/commands/config'
import { docs } from '@/commands/docs'
import { polar } from '@/commands/home'
import { update } from '@/commands/update'
import { webhook } from '@/commands/webhook'

const cliCommands = [auth, agent, config, docs, webhook, update]

export const program = polar.pipe(
  Command.withSubcommands([
    { group: 'CLI COMMANDS', commands: cliCommands },
    { group: 'API RESOURCES', commands },
  ]),
  Command.withGlobalFlags([Output]),
)

const sharedBuiltIns = [
  GlobalFlag.Version,
  GlobalFlag.Completions,
  GlobalFlag.LogLevel,
]

export const builtIns = [Help, ...sharedBuiltIns]

export const referenceBuiltIns = [GlobalFlag.Help, ...sharedBuiltIns]
