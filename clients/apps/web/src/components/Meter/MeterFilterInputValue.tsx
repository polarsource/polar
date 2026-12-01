'use client'

import { Input } from '@polar-sh/orbit'
import { ControllerRenderProps, FieldPath, FieldValues } from 'react-hook-form'
import { EventNameInput } from './EventNameInput'

interface ValueInputProps {
  field: ControllerRenderProps<FieldValues, FieldPath<FieldValues>>
}

const TimestampInput = ({ field }: ValueInputProps) => {
  return (
    <Input
      {...field}
      value={field.value ?? ''}
      placeholder="unix timestamp"
      autoComplete="off"
      className="font-mono text-xs"
      onChange={(e) => {
        const val = e.target.value
        const intVal = parseInt(val, 10)
        if (!isNaN(intVal)) {
          field.onChange(intVal)
        } else {
          field.onChange(val)
        }
      }}
    />
  )
}

const MetadataInput = ({ field }: ValueInputProps) => {
  return (
    <Input
      {...field}
      value={field.value ?? ''}
      autoComplete="off"
      className="font-mono md:text-xs"
      placeholder="property value"
      onChange={(e) => {
        const val = e.target.value
        // Try parsing as float
        const floatVal = parseFloat(val)
        if (!isNaN(floatVal)) {
          field.onChange(floatVal)
          return
        }
        // Try parsing as boolean
        if (val.toLowerCase() === 'true') {
          field.onChange(true)
          return
        }
        if (val.toLowerCase() === 'false') {
          field.onChange(false)
          return
        }
        // Fallback to string
        field.onChange(val)
      }}
    />
  )
}

interface MeterFilterInputValueProps {
  field: ControllerRenderProps<FieldValues, FieldPath<FieldValues>>
  property: string
  organizationId: string
}

const MeterFilterInputValue = ({
  field,
  property,
  organizationId,
}: MeterFilterInputValueProps) => {
  switch (property) {
    case 'name':
      return (
        <EventNameInput
          organizationId={organizationId}
          value={typeof field.value === 'string' ? field.value : ''}
          onChange={field.onChange}
        />
      )
    case 'timestamp':
      return <TimestampInput field={field} />
    default:
      return <MetadataInput field={field} />
  }
}

export default MeterFilterInputValue
