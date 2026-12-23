'use client'

import { EventTimestamp } from '@/components/Events/EventTimestamp'
import PaymentMethod from '@/components/PaymentMethod/PaymentMethod'
import PaymentStatus from '@/components/PaymentStatus/PaymentStatus'
import { CondensedTableEmpty } from '@/components/Shared/CondensedTable'
import {
  AMOUNT,
  DATE,
  LIMIT,
  SectionTable,
  STATUS,
} from '@/components/Shared/SectionTable'
import { usePayments } from '@/hooks/queries/payments'
import { getPaymentDeclineMessage } from '@/utils/payment'
import { schemas } from '@polar-sh/client'
import { formatCurrency } from '@polar-sh/currency'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { CreditCard } from '@polar-sh/orbit/icons'
import { useRouter } from 'next/navigation'
import { useState } from 'react'

interface CustomerPaymentsTableProps {
  organization: schemas['Organization']
  customer: schemas['Customer']
}

const MethodCell = ({ payment }: { payment: schemas['Payment'] }) => {
  const declineReason = getPaymentDeclineMessage(payment)
  return (
    <>
      <Box flexShrink={0}>
        <PaymentMethod payment={payment} />
      </Box>
      {declineReason && (
        <Text color="muted" truncate title={declineReason}>
          {declineReason}
        </Text>
      )}
    </>
  )
}

export const CustomerPaymentsTable = ({
  organization,
  customer,
}: CustomerPaymentsTableProps) => {
  const router = useRouter()
  const [page, setPage] = useState(1)
  const { data, isLoading, isError } = usePayments(customer.organization_id, {
    customer_id: customer.id,
    page,
    limit: LIMIT,
    sorting: ['-created_at'],
  })
  const rows = data?.items ?? []

  return (
    <SectionTable
      title="Payments"
      rows={rows}
      getRowId={(payment) => payment.id}
      isLoading={isLoading}
      canSelect={(payment) => payment.order_id !== null}
      onSelect={(id) => {
        const orderId = rows.find((payment) => payment.id === id)?.order_id
        if (orderId) {
          router.push(`/dashboard/${organization.slug}/sales/${orderId}`)
        }
      }}
      pagination={{
        page,
        totalPages: data?.pagination.max_page ?? page,
        onPageChange: setPage,
      }}
      empty={
        isError ? (
          <CondensedTableEmpty
            icon={CreditCard}
            title="Payments failed to load"
          />
        ) : (
          <CondensedTableEmpty
            icon={CreditCard}
            title="No payments yet"
            description="Every attempt to charge this customer shows up here."
          />
        )
      }
      columns={[
        {
          id: 'method',
          header: 'Method',
          meta: { grow: 1, minWidth: 186, skeleton: [110, 90] },
          cell: ({ row }) => <MethodCell payment={row.original} />,
        },
        {
          id: 'status',
          header: 'Status',
          meta: { ...STATUS, width: 156, skeleton: [72] },
          cell: ({ row }) => <PaymentStatus payment={row.original} />,
        },
        {
          id: 'date',
          header: 'Date',
          meta: { ...DATE, skeleton: [88] },
          cell: ({ row }) => (
            <EventTimestamp
              timestamp={row.original.created_at}
              focusable={false}
            />
          ),
        },
        {
          id: 'amount',
          header: 'Amount',
          meta: { ...AMOUNT, skeleton: [48] },
          cell: ({ row: { original } }) => (
            <Text tabularNums>
              {formatCurrency('compact')(original.amount, original.currency)}
            </Text>
          ),
        },
      ]}
    />
  )
}
