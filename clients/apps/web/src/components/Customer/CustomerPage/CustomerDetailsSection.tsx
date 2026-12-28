'use client'

import { toast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { useWallets } from '@/hooks/queries'
import { formatCountry } from '@/utils/formatters'
import { formatCurrency } from '@polar-sh/currency'
import { schemas } from '@polar-sh/client'
import { Grid, Status, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check, Copy } from '@polar-sh/orbit/icons'
import FormattedDateTime from '@polar-sh/ui/components/atoms/FormattedDateTime'
import { formatState } from '@polar-sh/ui/lib/states'
import { PropsWithChildren, ReactNode, useEffect, useState } from 'react'
import { twMerge } from 'tailwind-merge'

interface CustomerDetailsSectionProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
}

const Section = ({ title, children }: PropsWithChildren<{ title: string }>) => (
  <Box as="section" flexDirection="column" rowGap="s">
    <Text as="h3">{title}</Text>
    <Box flexDirection="column">{children}</Box>
  </Box>
)

const Row = ({ label, value }: { label: string; value: ReactNode }) => (
  <div className="group/row">
    <Box
      alignItems="baseline"
      justifyContent="between"
      columnGap="xl"
      paddingVertical="s"
      borderTopWidth={1}
      borderStyle="solid"
      borderColor="border-secondary"
    >
      <Box flexShrink={0}>
        <Text color="muted">{label}</Text>
      </Box>
      <Box display="block" minWidth={0} textAlign="right">
        {typeof value === 'string' ? (
          <Text as="div" truncate title={value}>
            {value}
          </Text>
        ) : value ? (
          <Text as="div">{value}</Text>
        ) : (
          <Text color="muted">—</Text>
        )}
      </Box>
    </Box>
  </div>
)

const COPIED_DURATION_MS = 1500

const COPY_ICON_CLASS =
  'dark:text-polar-500 absolute top-1/2 right-full mr-1.5 size-3 -translate-y-1/2 text-gray-400'

const CopyValue = ({
  value,
  children,
}: {
  value: string
  children?: ReactNode
}) => {
  const [copied, setCopied] = useState(false)
  const safeCopy = useSafeCopy(toast)

  useEffect(() => {
    if (!copied) return
    const timeout = setTimeout(() => setCopied(false), COPIED_DURATION_MS)
    return () => clearTimeout(timeout)
  }, [copied])

  const copy = async () => {
    if (window.getSelection()?.toString()) return
    await safeCopy(value)
    setCopied(true)
  }

  return (
    <span
      role="button"
      tabIndex={0}
      className="group/copy relative inline-flex max-w-full min-w-0 cursor-pointer rounded-xs outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
      onClick={copy}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          copy()
        }
      }}
    >
      {copied ? (
        <Check className={COPY_ICON_CLASS} aria-hidden />
      ) : (
        <Copy
          className={twMerge(
            COPY_ICON_CLASS,
            'opacity-0 group-hover/row:opacity-100 group-focus-visible/copy:opacity-100',
          )}
          aria-hidden
        />
      )}
      {children ?? (
        <Text as="span" truncate title={value}>
          {value}
        </Text>
      )}
      <span role="status" className="sr-only">
        {copied && 'Copied'}
      </span>
    </span>
  )
}

const copyable = (value: string | null | undefined) =>
  value ? <CopyValue value={value} /> : null

const getAddressLines = (address: schemas['Customer']['billing_address']) =>
  [
    address?.line1,
    address?.line2,
    [address?.postal_code, address?.city].filter(Boolean).join(' '),
    address?.state && formatState(address.country, address.state),
  ].filter((line): line is string => !!line)

const AddressValue = ({ lines }: { lines: string[] }) => (
  <CopyValue value={lines.join('\n')}>
    <Box as="span" display="flex" flexDirection="column" maxWidth="100%">
      {lines.map((line) => (
        <Text key={line} as="span" truncate>
          {line}
        </Text>
      ))}
    </Box>
  </CopyValue>
)

// Titled sections of hairline label/value rows, side by side from md, with long values
// truncated (copying still takes the full value).
export const CustomerDetailsSection = ({
  organization,
  customer,
}: CustomerDetailsSectionProps) => {
  const addressLines = getAddressLines(customer.billing_address)
  const { data: billingWallets } = useWallets(organization.id, {
    customer_id: customer.id,
    type: 'billing',
  })
  const balance =
    billingWallets && billingWallets.items.length > 0
      ? billingWallets.items
          .map((wallet) =>
            formatCurrency('statistics')(wallet.balance, wallet.currency),
          )
          .join(', ')
      : null

  return (
    <Grid
      templateColumns={{
        base: 'minmax(0, 1fr)',
        md: 'repeat(2, minmax(0, 1fr))',
      }}
      columnGap="3xl"
      rowGap="2xl"
      alignItems="start"
    >
      <Section title="Details">
        <Row label="ID" value={copyable(customer.id)} />
        <Row label="External ID" value={copyable(customer.external_id)} />
        <Row label="Email" value={copyable(customer.email)} />
        <Row label="Name" value={copyable(customer.name)} />
        <Row
          label="Type"
          value={
            <Status
              color={customer.type === 'team' ? 'purple' : 'gray'}
              size="small"
              status={customer.type === 'team' ? 'Team' : 'Individual'}
            />
          }
        />
        <Row
          label="Created"
          value={<FormattedDateTime datetime={customer.created_at} />}
        />
      </Section>
      <Section title="Billing">
        <Row label="Balance" value={balance} />
        <Row label="Name" value={copyable(customer.billing_name)} />
        <Row
          label="Tax ID"
          value={
            customer.tax_id ? (
              <Box alignItems="center" justifyContent="end" columnGap="s">
                <CopyValue value={customer.tax_id[0]} />
                <Status
                  color="gray"
                  size="small"
                  status={customer.tax_id[1]
                    .toLocaleUpperCase()
                    .replace('_', ' ')}
                />
              </Box>
            ) : null
          }
        />
        <Row
          label="Address"
          value={
            addressLines.length > 0 ? (
              <AddressValue lines={addressLines} />
            ) : null
          }
        />
        <Row
          label="Country"
          value={
            customer.billing_address?.country
              ? copyable(formatCountry(customer.billing_address.country))
              : null
          }
        />
      </Section>
      {Object.keys(customer.metadata).length > 0 && (
        <Section title="Metadata">
          {Object.entries(customer.metadata).map(([key, value]) => (
            <Row key={key} label={key} value={copyable(String(value))} />
          ))}
        </Section>
      )}
    </Grid>
  )
}
