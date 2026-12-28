'use client'

import {
  Check,
  ChevronsUpDown,
  LoaderCircle as Loader2,
} from '@polar-sh/orbit/icons'
import * as React from 'react'

import { Button } from '@polar-sh/orbit/ui/button'
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command'
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '@/components/ui/popover'
import { cn } from '@/lib/utils'

export interface ComboboxProps<T> {
  // Data
  items: T[]
  value: string | null
  selectedItem: T | null

  // Callbacks
  onChange: (value: string | null) => void
  onQueryChange: (query: string) => void
  getItemValue: (item: T) => string
  getItemLabel: (item: T) => string

  // Optional customization
  renderItem?: (item: T) => React.ReactNode
  isLoading?: boolean

  // Text customization
  placeholder?: string
  searchPlaceholder?: string
  emptyLabel?: string

  // Styling
  className?: string
  popoverClassName?: string
  popoverAlign?: 'start' | 'center' | 'end'

  // State
  disabled?: boolean
}

export function Combobox<T>({
  items,
  value,
  selectedItem,
  onChange,
  onQueryChange,
  getItemValue,
  getItemLabel,
  renderItem,
  isLoading = false,
  placeholder = 'Select a value',
  searchPlaceholder = 'Search…',
  emptyLabel = 'No results found',
  className,
  popoverClassName,
  popoverAlign,
  disabled = false,
}: ComboboxProps<T>) {
  const [open, setOpen] = React.useState(false)
  const [query, setQuery] = React.useState('')
  const inputRef = React.useRef<HTMLInputElement>(null)

  const handleQueryChange = React.useCallback(
    (newQuery: string) => {
      setQuery(newQuery)
      onQueryChange(newQuery)
    },
    [onQueryChange],
  )

  const handleSelect = React.useCallback(
    (itemValue: string) => {
      const newValue = itemValue === value ? null : itemValue
      onChange(newValue)
      setOpen(false)
    },
    [onChange, value],
  )

  const handleTriggerKeyDown = React.useCallback(
    (event: React.KeyboardEvent<HTMLButtonElement>) => {
      if (disabled || event.ctrlKey || event.metaKey || event.altKey) return

      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault()
        setOpen(true)
        return
      }

      if (event.key.length === 1 && event.key !== ' ') {
        event.preventDefault()
        handleQueryChange(event.key)
        setOpen(true)
      }
    },
    [disabled, handleQueryChange],
  )

  const handleOpenAutoFocus = React.useCallback((event: Event) => {
    const input = inputRef.current
    if (!input) return
    event.preventDefault()
    input.focus()
    input.setSelectionRange(input.value.length, input.value.length)
  }, [])

  const selectedLabel = React.useMemo(() => {
    if (!value || !selectedItem) return null
    return getItemLabel(selectedItem)
  }, [value, selectedItem, getItemLabel])

  return (
    <Popover open={open && !disabled} onOpenChange={setOpen}>
      <span className={cn('block w-full', disabled && 'cursor-not-allowed')}>
        <PopoverTrigger asChild>
          <Button
            variant="outline"
            role="combobox"
            aria-expanded={open}
            disabled={disabled}
            onKeyDown={handleTriggerKeyDown}
            className={cn(
              'dark:bg-polar-800 dark:hover:bg-polar-700 dark:hover:border-polar-700 dark:border-polar-700 flex w-full flex-row justify-between gap-x-2 rounded-lg border border-gray-200 bg-white px-3 shadow-xs transition-colors hover:bg-gray-50 hover:text-black focus-visible:border-gray-400 focus-visible:ring-[3px] focus-visible:ring-gray-400/20 focus-visible:ring-offset-0 dark:hover:text-white dark:focus-visible:border-polar-500/70 dark:focus-visible:ring-polar-500/20',
              className,
            )}
          >
            {selectedLabel ?? placeholder}
            <ChevronsUpDown className="opacity-50" />
          </Button>
        </PopoverTrigger>
      </span>
      <PopoverContent
        align={popoverAlign}
        onOpenAutoFocus={handleOpenAutoFocus}
        className={cn(
          'w-(--radix-popover-trigger-width) rounded-xl p-0',
          popoverClassName,
        )}
      >
        <Command shouldFilter={false} className="rounded-xl">
          <CommandInput
            ref={inputRef}
            placeholder={searchPlaceholder}
            className="h-9 border-0 focus:ring-0 focus:outline-0"
            value={query}
            onValueChange={handleQueryChange}
          />
          <CommandList>
            {isLoading ? (
              <div className="flex items-center justify-center py-6">
                <Loader2 className="h-4 w-4 animate-spin opacity-50" />
              </div>
            ) : items.length === 0 ? (
              <CommandEmpty>{emptyLabel}</CommandEmpty>
            ) : (
              <CommandGroup>
                {items.map((item) => {
                  const itemValue = getItemValue(item)
                  const itemLabel = getItemLabel(item)
                  const isSelected = value === itemValue

                  return (
                    <CommandItem
                      key={itemValue}
                      value={itemValue}
                      onSelect={handleSelect}
                      className="rounded-md text-black dark:text-white"
                    >
                      {renderItem ? renderItem(item) : itemLabel}
                      <Check
                        className={cn(
                          'ml-auto',
                          isSelected ? 'opacity-100' : 'opacity-0',
                        )}
                      />
                    </CommandItem>
                  )
                })}
              </CommandGroup>
            )}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  )
}
