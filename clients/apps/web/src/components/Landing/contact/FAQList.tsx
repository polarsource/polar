'use client'

import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@polar-sh/ui/components/atoms/Accordion'
import { ReactNode } from 'react'

export interface FAQ {
  question: string
  answer: ReactNode
}

export const FAQList = ({ faqs }: { faqs: FAQ[] }) => (
  <Accordion type="multiple" className="flex flex-col">
    {faqs.map((faq, i) => (
      <AccordionItem
        key={faq.question}
        value={`faq-${i}`}
        className="dark:border-polar-700 rounded-none! border-b border-gray-200 px-0!"
      >
        <AccordionTrigger className="py-5 text-left text-base hover:no-underline">
          {faq.question}
        </AccordionTrigger>
        <AccordionContent>
          <Box display="block" paddingBottom="m" maxWidth="42rem">
            <Text variant="body" color="muted">
              {faq.answer}
            </Text>
          </Box>
        </AccordionContent>
      </AccordionItem>
    ))}
  </Accordion>
)
