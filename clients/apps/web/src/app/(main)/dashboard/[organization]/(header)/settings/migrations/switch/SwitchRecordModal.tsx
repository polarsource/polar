'use client'

import { DetailCell } from '@/components/Orders/OrderSection'
import { Alert, InlineModalHeader, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { assessmentFacts } from '../review/assessmentFacts'
import { RecordCard, TaxAfterSwitchField } from '../review/ReviewRecordFields'
import { discountedPriceLabel } from '../review/reviewRows'
import { paymentMethodDetail } from './cardStatus'
import { SwitchStatusIndicator } from './SwitchStatusIndicator'
import { periodEndMoveNotice } from './switchCopy'
import { needsAttention, SwitchRow } from './switchRows'

export function SwitchRecordModal({
  row,
  migrationId,
  readOnly = false,
  onClose,
}: {
  row: SwitchRow
  migrationId: string
  readOnly?: boolean
  onClose: () => void
}) {
  const facts = assessmentFacts(row)
  const discount = row.discount_name
    ? row.discount_code
      ? `${row.discount_name} (${row.discount_code})`
      : row.discount_name
    : null
  const discountedPrice = discountedPriceLabel(row)
  const showCustomer = Boolean(
    facts.customerName || row.customer_email || facts.customerId,
  )
  const periodEndNotice = periodEndMoveNotice(row)

  return (
    <Box flexDirection="column" height="100%">
      <InlineModalHeader hide={onClose}>
        <Text variant="title" as="h2">
          {row.customer_email || row.title}
        </Text>
      </InlineModalHeader>

      <Box
        flexDirection="column"
        rowGap="xl"
        padding="xl"
        flex={1}
        minWidth={0}
        overflowY="auto"
      >
        <Box
          flexDirection="column"
          rowGap="l"
          padding="l"
          borderRadius="l"
          borderWidth={1}
          borderStyle="solid"
          borderColor="border-primary"
        >
          <Box alignItems="center" justifyContent="between" columnGap="m">
            <Text variant="title" as="h3">
              Before switch
            </Text>
            <SwitchStatusIndicator row={row} />
          </Box>
          {periodEndNotice ? (
            <Box>
              <Alert
                variant="warning"
                title="Cancels at period end"
                description={periodEndNotice}
              />
            </Box>
          ) : row.cutover_error ? (
            <Box>
              <Alert
                variant={needsAttention(row) ? 'warning' : 'info'}
                title={
                  row.cutover_status === 'failed'
                    ? 'This one failed'
                    : 'Not switched'
                }
                description={row.cutover_error}
              />
            </Box>
          ) : null}
          <TaxAfterSwitchField
            row={row}
            migrationId={migrationId}
            readOnly={readOnly}
          />
        </Box>

        {showCustomer ? (
          <RecordCard title="Customer">
            {facts.customerName ? (
              <DetailCell label="Name" value={facts.customerName} />
            ) : null}
            {row.customer_email ? (
              <DetailCell label="Email" value={row.customer_email} />
            ) : null}
            {facts.customerId ? (
              <DetailCell
                label="Source customer ID"
                value={facts.customerId}
                monospace
              />
            ) : null}
          </RecordCard>
        ) : null}

        {facts.showProduct ? (
          <RecordCard title="Product">
            {facts.productName ? (
              <DetailCell label="Name" value={facts.productName} />
            ) : null}
            {facts.price ? (
              <DetailCell label="Price" value={facts.price} />
            ) : null}
            {facts.interval ? (
              <DetailCell label="Renewal interval" value={facts.interval} />
            ) : null}
            {facts.productId ? (
              <DetailCell
                label="Source product ID"
                value={facts.productId}
                monospace
              />
            ) : null}
          </RecordCard>
        ) : null}

        <RecordCard
          title="Subscription"
          action={<SwitchStatusIndicator row={row} />}
        >
          {facts.status ? (
            <DetailCell label="Status" value={facts.status} />
          ) : null}
          <DetailCell label="Payment method" value={paymentMethodDetail(row)} />
          {discount ? <DetailCell label="Discount" value={discount} /> : null}
          {discountedPrice ? (
            <DetailCell label="Price after discount" value={discountedPrice} />
          ) : null}
          <DetailCell label="Renewal at source" value={facts.renewal} />
          {facts.automaticTax ? (
            <DetailCell
              label="Automatic tax at source"
              value={facts.automaticTax}
            />
          ) : null}
          <DetailCell
            label="Source subscription ID"
            value={facts.sourceId}
            monospace
          />
        </RecordCard>
      </Box>
    </Box>
  )
}
