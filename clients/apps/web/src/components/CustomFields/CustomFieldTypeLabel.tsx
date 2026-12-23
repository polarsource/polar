import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import CustomFieldTypeIcon from './CustomFieldTypeIcon'

const getLabel = (type: schemas['CustomFieldType']) => {
  switch (type) {
    case 'text':
      return 'Text'
    case 'number':
      return 'Number'
    case 'date':
      return 'Date'
    case 'checkbox':
      return 'Checkbox'
    case 'select':
      return 'Select'
  }
}

const CustomFieldTypeLabel = ({
  type,
}: {
  type: schemas['CustomFieldType']
}) => {
  const label = getLabel(type)

  return (
    <Box alignItems="center" gap="s">
      <Box as="span" display="inline-flex" color="text-secondary">
        <CustomFieldTypeIcon type={type} size={16} />
      </Box>
      <Text as="span">{label}</Text>
    </Box>
  )
}

export default CustomFieldTypeLabel
