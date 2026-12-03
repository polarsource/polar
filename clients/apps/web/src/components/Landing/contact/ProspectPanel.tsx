'use client'

import { Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useState } from 'react'
import { EligibilityCheck } from './EligibilityCheck'
import { FAQ, FAQList } from './FAQList'
import { ActionCard, PanelSection } from './PanelSection'
import { SalesForm } from './SalesForm'

const FAQS: FAQ[] = [
  {
    question: 'How do I know for sure whether I’m approved?',
    answer:
      'Create an organization and submit it for review in the dashboard. The automated review checks your product against the Acceptable Use Policy and usually answers in a couple of minutes. If you disagree with the result, you can appeal from the dashboard.',
  },
  {
    question: 'Do I need a company to sell on Polar?',
    answer:
      'No. You can sell as an individual in any country where Polar can pay out to individuals.',
  },
  {
    question: 'Do I need Stripe in my country?',
    answer:
      'No. Polar charges your customers as the Merchant of Record and only uses Stripe Connect Express to pay you out, which covers more countries than Stripe Payments.',
  },
  {
    question: 'Will emailing support speed up my review?',
    answer:
      'No. Reviews happen in the dashboard, and appeals are answered there by the review team.',
  },
  {
    question: 'What does Polar cost?',
    answer:
      'You can start for free and only pay transaction fees when you sell. Paid plans lower the fees and add prioritized support.',
  },
]

export const ProspectPanel = ({
  showSalesForm: initialShowSalesForm,
}: {
  showSalesForm: boolean
}) => {
  const [showSalesForm, setShowSalesForm] = useState(initialShowSalesForm)

  return (
    <Box flexDirection="column" rowGap={{ base: '3xl', md: '4xl' }}>
      <PanelSection
        title="Can I sell this on Polar?"
        description="Polar is built for software and digital products. Pick what you sell to see how it fits."
      >
        <EligibilityCheck />
      </PanelSection>

      <PanelSection title="Common questions">
        <FAQList faqs={FAQS} />
      </PanelSection>

      <PanelSection
        title="Talk to sales"
        description="For established businesses moving meaningful volume, migrating from another provider, or needing custom terms."
      >
        {showSalesForm ? (
          <SalesForm />
        ) : (
          <ActionCard
            title="Planning a larger rollout?"
            description="Tell us about your business and someone from our team will reply by email."
            action={
              <Button
                variant="secondary"
                onClick={() => setShowSalesForm(true)}
              >
                Contact sales
              </Button>
            }
          />
        )}
      </PanelSection>
    </Box>
  )
}
