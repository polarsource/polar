// Generated CLI resource command. Do not edit.
import { Command } from 'effect/cli'
import { command as createCheckouts } from './create'
import { command as getCheckouts } from './get'
import { command as listCheckouts } from './list'
import { command as updateCheckouts } from './update'

export const command = Command.make('checkouts').pipe(
  Command.withSubcommands([
    createCheckouts,
    getCheckouts,
    listCheckouts,
    updateCheckouts,
  ]),
)
