import { Predicate } from 'effect'
import { CliError, CliOutput } from 'effect/cli'

const GUESSED = new Map([
  ['listen', 'webhook listen'],
  ['trigger', 'webhook trigger'],
  ['login', 'auth login'],
  ['logout', 'auth logout'],
  ['whoami', 'auth whoami'],
  ['org', 'auth org'],
  ['auth status', 'auth whoami'],
  ['events list', 'events list_names'],
  ['webhook_endpoints', 'webhooks'],
  ['webhooks list', 'webhooks list_webhook_endpoints'],
  ['webhooks listen', 'webhook listen'],
  ['webhooks trigger', 'webhook trigger'],
])

const suggestGuessed = (error: CliError.CliError) => {
  if (!Predicate.isTagged(error, 'UnknownSubcommand')) return error
  const intended = GUESSED.get(
    [...(error.parent ?? []).slice(1), error.subcommand].join(' '),
  )
  return intended === undefined
    ? error
    : new CliError.UnknownSubcommand({
        subcommand: error.subcommand,
        parent: error.parent,
        suggestions: [intended],
      })
}

const suggestPositionalId = (error: CliError.CliError) =>
  error._tag === 'UnrecognizedOption' &&
  error.option === '--id' &&
  error.suggestions.length === 0
    ? new CliError.UnrecognizedOption({
        option: error.option,
        command: error.command,
        suggestions: [[...(error.command ?? []), '<id>'].join(' ')],
      })
    : error

const base = CliOutput.defaultFormatter()

export const formatter: CliOutput.Formatter = {
  ...base,
  formatErrors: (errors) =>
    base.formatErrors(errors.map(suggestGuessed).map(suggestPositionalId)),
}
