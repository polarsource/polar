'use client'

import { Button, SegmentedControl, Text } from '@polar-sh/orbit'
import { useEffect, useState } from 'react'
import { highlight, type TokenKind } from './highlight'

const GUIDES = {
  agent: `# Install the CLI
curl -fsSL https://polar.sh/install.sh | bash

# Equip Claude Code, Codex or Cursor
polar agent setup

# Ask for billing
claude "Add Polar billing to this project: products, checkout, webhooks and paid features."`,
  cli: `# Install the CLI
curl -fsSL https://polar.sh/install.sh | bash

# Sign in to a sandbox
polar auth login --sandbox

# Keep your pricing in your repository
polar config init
polar config publish

# Receive webhooks on your machine
polar webhook listen 3000/api/webhooks`,
  sdk: `// npm install @polar-sh/sdk
import { createPolar } from '@polar-sh/sdk/2026-10'

const polar = createPolar({ accessToken: process.env.POLAR_ACCESS_TOKEN! })

// Send usage as it happens
await polar.events.ingest({
  events: [
    { name: 'completion', external_customer_id: 'acme', metadata: { tokens: 1250 } },
  ],
})`,
}

type Guide = keyof typeof GUIDES

const OPTIONS: { value: Guide; label: string }[] = [
  { value: 'agent', label: 'Your agent' },
  { value: 'cli', label: 'CLI' },
  { value: 'sdk', label: 'SDK' },
]

export const COLOR: Record<TokenKind, string> = {
  plain: 'text-[#111112]',
  comment: 'text-[#9a9b9d]',
  string: 'text-[#17633a]',
  keyword: 'text-[#6d4bc4]',
  command: 'text-[#6d4bc4]',
  flag: 'text-[#6b6c6e]',
  number: 'text-[#a3541a]',
  property: 'text-[#1f5fa8]',
}

/** The ways to set Polar up, one at a time on a white sheet that keeps its height, ready to copy. */
export const SetupGuide = () => {
  const [guide, setGuide] = useState<Guide>('agent')
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(false), 1600)
    return () => window.clearTimeout(timer)
  }, [copied])

  return (
    <div className="flex flex-col gap-3 rounded-lg bg-[#f4f4f4] p-3">
      <div className="flex items-center justify-between gap-3">
        <SegmentedControl
          options={OPTIONS}
          value={guide}
          onChange={(value) => {
            setGuide(value)
            setCopied(false)
          }}
        />
        <Button
          size="sm"
          variant="ghost"
          onClick={async () => {
            await navigator.clipboard.writeText(GUIDES[guide])
            setCopied(true)
          }}
        >
          {copied ? 'Copied' : 'Copy'}
        </Button>
      </div>
      <div className="min-h-[23rem] rounded-md bg-white p-6 md:p-8">
        {GUIDES[guide].split('\n').map((line, index) => (
          <div key={index} className="wrap-anywhere whitespace-pre-wrap">
            {line ? (
              highlight(line, guide === 'sdk' ? 'ts' : 'shell').map(
                ([kind, text], at) => (
                  <span key={at} className={COLOR[kind]}>
                    <Text variant="default" as="span" color="inherit" monospace>
                      {text}
                    </Text>
                  </span>
                ),
              )
            ) : (
              <br />
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
