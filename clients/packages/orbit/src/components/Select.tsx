'use client'

import * as React from 'react'

import {
  SelectContent as SelectContentPrimitive,
  SelectGroup as SelectGroupPrimitive,
  SelectItem as SelectItemPrimitive,
  SelectLabel as SelectLabelPrimitive,
  Select as SelectPrimitive,
  SelectSeparator as SelectSeparatorPrimitive,
  SelectTrigger as SelectTriggerPrimitive,
  SelectValue as SelectValuePrimitive,
} from './ui/select'
import { Trigger as SelectTriggerBase } from '@radix-ui/react-select'
import { twMerge } from 'tailwind-merge'

const Select = SelectPrimitive

const SelectGroup = SelectGroupPrimitive

const SelectValue = ({
  ...props
}: React.ComponentProps<typeof SelectValuePrimitive>) => (
  <SelectValuePrimitive translate="no" {...props} />
)
SelectValue.displayName = SelectValuePrimitive.displayName

const SelectTrigger = ({
  ref,
  className,
  children,
  ...props
}: React.ComponentProps<typeof SelectTriggerPrimitive>) => (
  <SelectTriggerPrimitive
    ref={ref}
    className={twMerge(
      'dark:bg-polar-800 dark:hover:bg-polar-700 dark:hover:border-polar-700 dark:border-polar-700 flex cursor-pointer flex-row gap-x-2 rounded-xl border border-gray-200 bg-white px-3 shadow-xs transition-colors hover:border-gray-300 dark:text-white text-black focus:border-gray-400 focus:ring-[3px] focus:ring-gray-400/20 focus:ring-offset-0 dark:focus:border-polar-500/70 dark:focus:ring-polar-500/20',
      className,
    )}
    {...props}
  >
    {children}
  </SelectTriggerPrimitive>
)
SelectTrigger.displayName = SelectTriggerPrimitive.displayName

const SelectContent = ({
  ref,
  className,
  children,
  position = 'popper',
  ...props
}: React.ComponentProps<typeof SelectContentPrimitive>) => (
  <SelectContentPrimitive
    ref={ref}
    position={position}
    className={twMerge('dark:bg-polar-800 rounded-xl border-none', className)}
    translate="no"
    {...props}
  >
    {children}
  </SelectContentPrimitive>
)
SelectContent.displayName = SelectContentPrimitive.displayName

const SelectLabel = ({
  ref,
  className,
  ...props
}: React.ComponentProps<typeof SelectLabelPrimitive>) => (
  <SelectLabelPrimitive ref={ref} className={className} {...props} />
)
SelectLabel.displayName = SelectLabelPrimitive.displayName

const SelectItem = ({
  ref,
  className,
  children,
  ...props
}: React.ComponentProps<typeof SelectItemPrimitive>) => (
  <SelectItemPrimitive
    ref={ref}
    className={twMerge(className, 'cursor-pointer rounded-lg')}
    {...props}
  >
    <div>{children}</div>
  </SelectItemPrimitive>
)
SelectItem.displayName = SelectItemPrimitive.displayName

const SelectSeparator = ({
  ref,
  className,
  ...props
}: React.ComponentProps<typeof SelectSeparatorPrimitive>) => (
  <SelectSeparatorPrimitive
    ref={ref}
    className={twMerge('', className)}
    {...props}
  />
)
SelectSeparator.displayName = SelectSeparatorPrimitive.displayName

export {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectSeparator,
  SelectTrigger,
  SelectTriggerBase,
  SelectValue,
}
