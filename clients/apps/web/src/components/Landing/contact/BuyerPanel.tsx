import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { FAQ, FAQList } from './FAQList'
import { ActionCard, PanelSection } from './PanelSection'

const STEPS = [
  {
    title: 'Find your receipt',
    description:
      'Search your inbox for the order confirmation from Polar. It names the store you bought from.',
  },
  {
    title: 'Manage your purchase',
    description:
      'Use the link in that email to open the store’s customer portal. There you can cancel a subscription, update your card, download invoices and get access to what you bought.',
  },
  {
    title: 'Contact the seller',
    description:
      'The store that sold you the product handles product support and refund requests. Their contact details are on their website and in the customer portal.',
  },
]

const FAQS: FAQ[] = [
  {
    question: 'Why do I see a charge from Polar?',
    answer:
      'Polar is the Merchant of Record for software companies. When you buy from one of them, Polar processes the payment and handles sales tax, so the charge comes from Polar rather than from the store itself.',
  },
  {
    question: 'How do I cancel my subscription?',
    answer:
      'Open the customer portal with the link in your order confirmation email and cancel from there. If you can’t find the email, the store’s website usually links to its portal and can send you a new sign-in link.',
  },
  {
    question: 'How do I get a refund?',
    answer:
      'Ask the store you bought from. Each seller sets its own refund policy and can issue refunds directly from Polar.',
  },
  {
    question: 'I paid but can’t access what I bought.',
    answer:
      'Check the customer portal first: license keys, downloads and access invites are listed there. If something is missing, contact the seller, who can grant access again.',
  },
  {
    question: 'I don’t recognize this charge.',
    answer:
      'Search your inbox for a receipt from Polar for the same amount. It tells you which store you bought from. If you didn’t make the purchase, report it below rather than disputing it with your bank first: we can usually resolve it faster.',
  },
]

const REPORT_SUBJECT = 'Unrecognized charge'
const REPORT_BODY = [
  'Date of the charge:',
  'Amount and currency:',
  'Last 4 digits of the card:',
  'Order ID (from the receipt, if you have one):',
  '',
  'What happened:',
].join('\n')

const reportHref = `mailto:support@polar.sh?subject=${encodeURIComponent(
  REPORT_SUBJECT,
)}&body=${encodeURIComponent(REPORT_BODY)}`

export const BuyerPanel = () => (
  <Box flexDirection="column">
    <PanelSection
      title="Bought from a store on Polar?"
      subtitle="The store can help you fastest"
    >
      <Box as="ol" flexDirection="column" rowGap="m">
        {STEPS.map((step, i) => (
          <Box
            as="li"
            key={step.title}
            display="flex"
            columnGap="l"
            padding={{ base: 'xl', md: '2xl' }}
            backgroundColor="background-secondary"
          >
            <Text variant="heading-xxs" as="span" color="muted">
              {i + 1}
            </Text>
            <Box flexDirection="column" rowGap="xs">
              <Text variant="heading-xxs" as="h3">
                {step.title}
              </Text>
              <Text variant="body" color="muted" wrap="pretty">
                {step.description}
              </Text>
            </Box>
          </Box>
        ))}
      </Box>
    </PanelSection>

    <PanelSection
      title="Common questions"
      subtitle="Charges, cancellations and refunds"
    >
      <FAQList faqs={FAQS} />
    </PanelSection>

    <PanelSection
      title="Still need Polar?"
      subtitle="Only for charges you didn’t make"
    >
      <ActionCard
        title="Report a charge you didn’t make"
        description="For unauthorized or fraudulent charges only. For refunds and product questions, contact the store you bought from."
        action={
          <a href={reportHref}>
            <Button variant="secondary">Report a charge</Button>
          </a>
        }
      />
    </PanelSection>
  </Box>
)
