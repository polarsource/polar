// Generated CLI resource command. Do not edit.
import { Command } from 'effect/cli'
import { command as addEmbedHostsOrganizations } from './add_embed_hosts'
import { command as getOrganizations } from './get'
import { command as listOrganizations } from './list'
import { command as listEmbedHostsOrganizations } from './list_embed_hosts'
import { command as removeEmbedHostOrganizations } from './remove_embed_host'

export const command = Command.make('organizations').pipe(
  Command.withSubcommands([
    addEmbedHostsOrganizations,
    getOrganizations,
    listOrganizations,
    listEmbedHostsOrganizations,
    removeEmbedHostOrganizations,
  ]),
)
