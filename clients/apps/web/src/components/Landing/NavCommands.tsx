'use client'

import { Text } from '@polar-sh/orbit'
import { Check, Copy } from '@polar-sh/orbit/icons'
import { useEffect, useState } from 'react'
import type { NavMenuCommand } from './desktopNavigation'

/** Commands to run, one under the other on a pale card. The whole of each one copies it. */
export const NavCommands = ({ commands }: { commands: NavMenuCommand[] }) => {
  const [copied, setCopied] = useState<string>()

  useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(undefined), 1600)
    return () => window.clearTimeout(timer)
  }, [copied])

  return (
    <div className="flex min-h-44 grow flex-col divide-y divide-[#e4e4e4] overflow-hidden rounded-xl bg-[#f4f4f4]">
      {commands.map(({ name, command }) => {
        const isCopied = copied === command
        return (
          <button
            key={command}
            type="button"
            onClick={async () => {
              await navigator.clipboard.writeText(command)
              setCopied(command)
            }}
            className="group flex grow cursor-pointer flex-col justify-center gap-1.5 px-6 text-left transition-colors duration-150 hover:bg-[#ececec] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[#0a3cff]"
          >
            <span className="flex items-center justify-between text-[#6b6c6e]">
              <Text variant="body" as="span" color="inherit">
                {name}
              </Text>
              <span
                aria-hidden
                className={
                  isCopied
                    ? 'text-[#111112]'
                    : 'text-[#8a8b8d] transition-colors duration-150 group-hover:text-[#111112]'
                }
              >
                {isCopied ? <Check size={16} /> : <Copy size={16} />}
              </span>
            </span>
            <span className="whitespace-nowrap">
              <Text variant="default" as="span" color="inherit" monospace>
                {command}
              </Text>
            </span>
            <span className="sr-only" aria-live="polite">
              {isCopied ? 'Copied' : 'Copy'}
            </span>
          </button>
        )
      })}
    </div>
  )
}
