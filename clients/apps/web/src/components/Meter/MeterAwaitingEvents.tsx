'use client'

import { CopyButton } from '@/components/Events/CopyButton'
import {
  SyntaxHighlighterClient,
  SyntaxHighlighterProvider,
} from '@/components/SyntaxHighlighterShiki/SyntaxHighlighterClient'
import { schemas } from '@polar-sh/client'
import { SegmentedControl, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ArrowUpRight } from '@polar-sh/orbit/icons'
import { useState } from 'react'
import { getEventNames } from './meterDefinition'
import {
  getIngestSnippet,
  SNIPPET_LANGUAGES,
  type SnippetLanguage,
} from './meterSnippets'

// Shown until the meter's first event arrives.
export const MeterAwaitingEvents = ({ meter }: { meter: schemas['Meter'] }) => {
  const [language, setLanguage] = useState<SnippetLanguage>('typescript')
  const snippet = getIngestSnippet(meter, language)
  const eventName = getEventNames(meter.filter)[0]

  return (
    <Box
      flexDirection="column"
      borderRadius="l"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
      overflow="hidden"
    >
      <Box flexDirection="column" rowGap="s" padding="xl">
        <Heading level={2} size="xxs">
          Send your first{' '}
          {eventName ? (
            <Heading fontFamily="mono" as="span" size="xxs">
              {eventName}
            </Heading>
          ) : (
            'matching'
          )}{' '}
          event
        </Heading>
        <Text color="text-secondary" textWrap="pretty">
          Report usage from your backend as it happens. Usage, customers and
          events show up here as they arrive.
        </Text>
      </Box>
      <Box
        flexDirection="column"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
        backgroundColor="background-secondary"
      >
        <Box
          alignItems="center"
          justifyContent="between"
          gap="m"
          paddingHorizontal="l"
          paddingVertical="m"
        >
          <SegmentedControl<SnippetLanguage>
            options={SNIPPET_LANGUAGES}
            value={language}
            onChange={setLanguage}
          />
          <CopyButton value={snippet} label="Copy code" />
        </Box>
        <div className="overflow-x-auto px-4 pb-4 font-mono text-[13px] leading-relaxed">
          <SyntaxHighlighterProvider>
            <SyntaxHighlighterClient lang={language} code={snippet} />
          </SyntaxHighlighterProvider>
        </div>
      </Box>
      <Box
        alignItems="center"
        justifyContent="between"
        gap="m"
        paddingHorizontal="xl"
        paddingVertical="m"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
      >
        <Text fontSize={1} lineHeight="snug" color="text-secondary">
          Events are matched on their name and metadata, so send what the filter
          expects.
        </Text>
        <a
          href="https://polar.sh/docs/features/usage-based-billing/event-ingestion"
          target="_blank"
          rel="noopener noreferrer"
          className="flex shrink-0 items-center gap-1"
        >
          <Text fontSize={1} lineHeight="snug">
            Ingestion guide
          </Text>
          <ArrowUpRight className="size-3" />
        </a>
      </Box>
    </Box>
  )
}
