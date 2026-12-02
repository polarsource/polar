import {
  CalendarDays,
  CheckBox,
  List,
  Numbers,
  TextSnippet,
} from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import type { ReactNode } from 'react'

const iconMap: Record<schemas['CustomFieldType'], ReactNode> = {
  text: <TextSnippet fontSize="inherit" />,
  number: <Numbers fontSize="inherit" />,
  date: <CalendarDays size="1em" />,
  checkbox: <CheckBox fontSize="inherit" />,
  select: <List fontSize="inherit" />,
}

const CustomFieldTypeIcon = ({
  type,
}: {
  type: schemas['CustomFieldType']
}) => {
  return iconMap[type]
}

export default CustomFieldTypeIcon
