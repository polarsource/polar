import { schemas } from '@polar-sh/client'
import {
  CalendarDays,
  ChevronsUpDown,
  Hash,
  type LucideIcon,
  SquareCheck,
  Type,
} from '@polar-sh/orbit/icons'

const iconMap: Record<schemas['CustomFieldType'], LucideIcon> = {
  text: Type,
  number: Hash,
  date: CalendarDays,
  checkbox: SquareCheck,
  select: ChevronsUpDown,
}

const CustomFieldTypeIcon = ({
  type,
  size = '1em',
}: {
  type: schemas['CustomFieldType']
  size?: number | string
}) => {
  const Icon = iconMap[type]

  return <Icon size={size} aria-hidden />
}

export default CustomFieldTypeIcon
