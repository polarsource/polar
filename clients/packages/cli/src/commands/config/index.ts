import { Command } from 'effect/cli'
import { disable } from '@/commands/config/disable'
import { draft } from '@/commands/config/draft'
import { types } from '@/commands/config/types'
import { init } from '@/commands/config/init'
import { migrate } from '@/commands/config/migrate'
import { migrations } from '@/commands/config/migrations'
import { prune } from '@/commands/config/prune'
import { publish } from '@/commands/config/publish'
import { reset } from '@/commands/config/reset'
import { validate } from '@/commands/config/validate'

export const config = Command.make('config').pipe(
  Command.withDescription('Manage your billing configuration'),
  Command.withSubcommands([
    init,
    validate,
    draft,
    publish,
    migrate,
    migrations,
    reset,
    types,
    prune,
    disable,
  ]),
)
