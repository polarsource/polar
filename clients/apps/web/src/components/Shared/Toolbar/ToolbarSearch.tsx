import { isKeyHandledElsewhere } from '@/components/Shared/CondensedTable/CondensedTable'
import { Button, Input } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Search, X } from '@polar-sh/orbit/icons'
import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'

interface ToolbarSearchProps {
  value: string | null
  onChange: (value: string | null) => void
  placeholder: string
}

export const ToolbarSearch = ({
  value,
  onChange,
  placeholder,
}: ToolbarSearchProps) => {
  const inputRef = useRef<HTMLInputElement>(null)
  const [focused, setFocused] = useState(false)
  // Below md the field is folded into an icon and opens over the whole bar.
  const [open, setOpen] = useState(false)
  const expanded = open || !!value

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.key !== '/' ||
        event.metaKey ||
        event.ctrlKey ||
        event.altKey ||
        isKeyHandledElsewhere(event)
      ) {
        return
      }
      event.preventDefault()
      inputRef.current?.focus()
    }

    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [])

  const clear = () => {
    onChange(null)
    inputRef.current?.focus()
  }

  const expand = () => {
    // Focus inside the tap so mobile browsers open the keyboard.
    flushSync(() => setOpen(true))
    inputRef.current?.focus()
  }

  const cancel = () => {
    onChange(null)
    setOpen(false)
  }

  return (
    <>
      {!expanded && (
        <Button
          size="icon"
          variant="ghost"
          className="h-7 w-7 md:hidden [&_svg]:size-4!"
          aria-label="Search"
          onClick={expand}
        >
          <Search />
        </Button>
      )}
      <Box
        position={{ base: 'absolute', md: 'static' }}
        inset={{ base: 0, md: 'auto' }}
        display={{ base: expanded ? 'flex' : 'none', md: 'flex' }}
        alignItems="center"
        gap="s"
        px={{ base: 'l', md: 'none' }}
        zIndex={30}
      >
        {/* No token matches the dashboard panel's surface. */}
        <span className="dark:bg-polar-900 absolute inset-0 -z-10 bg-white md:hidden" />
        <Box position="relative" alignItems="center" flexGrow={1}>
          <Input
            ref={inputRef}
            type="search"
            aria-label="Search"
            className="dark:focus:border-polar-500 h-8 w-full rounded-full pr-8 pl-8.5 text-base shadow-none focus:border-gray-400 focus:shadow-xs focus:ring-0 focus-visible:ring-0 focus-visible:ring-offset-0 md:w-76 md:text-sm [&::-webkit-search-cancel-button]:appearance-none"
            preSlot={<Search className="size-3.5" />}
            placeholder={placeholder}
            value={value ?? ''}
            onChange={(event) => onChange(event.target.value || null)}
            onKeyDown={(event) => {
              if (event.key === 'Escape') {
                // Stops the native search input from also clearing the text.
                event.preventDefault()
                event.currentTarget.blur()
              }
            }}
            onFocus={() => setFocused(true)}
            onBlur={() => {
              setFocused(false)
              if (!value) setOpen(false)
            }}
          />
          <Box
            position="absolute"
            top={0}
            bottom={0}
            right="xs"
            alignItems="center"
            zIndex={20}
          >
            {value ? (
              <button
                type="button"
                aria-label="Clear search"
                className="dark:text-polar-500 hidden size-6 cursor-pointer items-center justify-center rounded-full text-gray-400 transition-colors hover:text-black md:flex dark:hover:text-white"
                onClick={clear}
              >
                <X className="size-3.5" />
              </button>
            ) : (
              !focused && (
                <Box
                  as="span"
                  aria-hidden
                  pr="s"
                  pointerEvents="none"
                  display={{ base: 'none', md: 'inline' }}
                >
                  <kbd className="dark:bg-polar-700 dark:text-polar-400 flex size-[18px] items-center justify-center rounded-[4px] bg-gray-100 font-mono text-[11px] leading-none text-gray-500">
                    /
                  </kbd>
                </Box>
              )
            )}
          </Box>
        </Box>
        <Button
          variant="secondary"
          size="icon"
          className="size-8 shrink-0 md:hidden [&_svg]:size-4!"
          aria-label="Close search"
          // Keeps the field focused so the tap is not lost to its blur.
          onMouseDown={(event) => event.preventDefault()}
          onClick={cancel}
        >
          <X />
        </Button>
      </Box>
    </>
  )
}
