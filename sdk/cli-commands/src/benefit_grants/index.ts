// Generated CLI resource command. Do not edit.
import { Command } from 'effect/cli'
import { command as createBenefitGrants } from './create'
import { command as listBenefitGrants } from './list'
import { command as revokeBenefitGrants } from './revoke'
import { command as updateBenefitGrants } from './update'

export const command = Command.make('benefit_grants').pipe(
  Command.withSubcommands([
    createBenefitGrants,
    listBenefitGrants,
    revokeBenefitGrants,
    updateBenefitGrants,
  ]),
)
