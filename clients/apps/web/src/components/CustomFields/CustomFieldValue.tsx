import { Check, X } from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { Box } from '@polar-sh/orbit/Box'

const numberFormat = new Intl.NumberFormat(undefined, {})

const CustomFieldValue = ({
  field,
  value,
}: {
  field: schemas['CustomField']
  value: string | number | boolean | undefined | null
}) => {
  if (value === undefined || value === null || value === '') {
    return '—'
  }

  switch (field.type) {
    case 'text':
      return (
        <Box as="span" whiteSpace="pre-wrap">
          {value}
        </Box>
      )
    case 'number':
      return numberFormat.format(value as number)
    case 'date':
      return <FormattedDateTime datetime={value as string} />
    case 'checkbox':
      return (
        <Box as="span" display="inline-flex" alignItems="center" columnGap="xs">
          {value === true ? (
            <Check size="1em" aria-hidden="true" />
          ) : (
            <X size="1em" aria-hidden="true" />
          )}
          {value === true ? 'Yes' : 'No'}
        </Box>
      )
    case 'select':
      // oxlint-disable-next-line no-case-declarations
      const option = field.properties.options.find(
        (option) => option.value === value,
      )
      return option ? option.label : value
  }
}

export default CustomFieldValue
