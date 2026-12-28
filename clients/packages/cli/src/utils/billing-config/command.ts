import { DEFAULT_CONFIG_FILES } from '@/schemas/BillingConfig'

const shellArg = (value: string) =>
  /^[\w@%+=:,./-]+$/.test(value) ? value : `'${value.replaceAll("'", `'\\''`)}'`

export const configCommand = (
  command: 'validate' | 'draft' | 'publish' | 'reset',
  { file, org }: { readonly file: string; readonly org?: string | undefined },
) =>
  [
    `polar config ${command}`,
    ...(DEFAULT_CONFIG_FILES.includes(file) ? [] : [shellArg(file)]),
    ...(org === undefined ? [] : [`--org ${shellArg(org)}`]),
  ].join(' ')
