import { DEFAULT_CONFIG_FILES } from '@/schemas/BillingConfig'

export const configCommand = (
  command: 'validate' | 'draft' | 'publish' | 'reset',
  { file, org }: { readonly file: string; readonly org?: string | undefined },
) =>
  [
    `polar config ${command}`,
    ...(DEFAULT_CONFIG_FILES.includes(file) ? [] : [file]),
    ...(org === undefined ? [] : [`--org ${org}`]),
  ].join(' ')
