// Generated CLI resource command. Do not edit.
import { Command } from 'effect/cli'
import { command as createOrganizationDomains } from './create'
import { command as deleteOrganizationDomains } from './delete'
import { command as listOrganizationDomains } from './list'
import { command as verifyOrganizationDomains } from './verify'

export const command = Command.make('organization_domains').pipe(
  Command.withSubcommands([
    createOrganizationDomains,
    deleteOrganizationDomains,
    listOrganizationDomains,
    verifyOrganizationDomains,
  ]),
)
