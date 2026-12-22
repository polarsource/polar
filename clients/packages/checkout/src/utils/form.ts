import type { schemas } from '@polar-sh/client'
import type {
  Control,
  FieldPath,
  FieldValues,
  UseFormReturn,
} from 'react-hook-form'

const isMountedPath = <TFieldValues extends FieldValues>(
  control: Control<TFieldValues>,
  path: string,
): boolean =>
  [...control._names.mount].some(
    (name) => name === path || name.startsWith(`${path}.`),
  )

// Errors on a path no field displays would be invisible, and would block every
// later submit since react-hook-form only revalidates mounted fields.
export const setServerValidationErrors = <TFieldValues extends FieldValues>(
  errors: schemas['ValidationError'][],
  {
    control,
    setError,
  }: Pick<UseFormReturn<TFieldValues>, 'control' | 'setError'>,
  {
    discriminators = [],
    aliases = {},
  }: { discriminators?: string[]; aliases?: Record<string, string> } = {},
): void => {
  const unplacedMessages: string[] = []
  errors.forEach((error) => {
    let loc = error.loc.slice(1)
    if (discriminators.includes(loc[0] as string)) {
      loc = loc.slice(1)
    }
    const path = loc.join('.')
    const fieldPath = aliases[path] ?? path
    if (fieldPath && isMountedPath(control, fieldPath)) {
      setError(fieldPath as FieldPath<TFieldValues>, {
        type: error.type,
        message: error.msg,
      })
    } else {
      unplacedMessages.push(error.msg)
    }
  })
  if (unplacedMessages.length > 0) {
    setError('root', { type: 'server', message: unplacedMessages.join(' ') })
  }
}
