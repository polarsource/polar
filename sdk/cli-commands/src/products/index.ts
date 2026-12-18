// Generated CLI resource command. Do not edit.
import { Command } from 'effect/cli'
import { command as createProducts } from './create'
import { command as deleteProducts } from './delete'
import { command as getProducts } from './get'
import { command as getExternalProducts } from './get_external'
import { command as listProducts } from './list'
import { command as updateProducts } from './update'
import { command as updateBenefitsProducts } from './update_benefits'

export const command = Command.make('products').pipe(
  Command.withSubcommands([
    createProducts,
    deleteProducts,
    getProducts,
    getExternalProducts,
    listProducts,
    updateProducts,
    updateBenefitsProducts,
  ]),
)
