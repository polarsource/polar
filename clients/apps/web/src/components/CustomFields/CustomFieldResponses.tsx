import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { OrderEntityLink } from '@/components/Orders/OrderEntityLink'
import { ProductEntityLink } from '@/components/Products/ProductEntityLink'
import ProductSelect from '@/components/Products/ProductSelect'
import {
  type CondensedTableColumn,
  CondensedTableEmpty,
  CondensedTableExpanderCell,
} from '@/components/Shared/CondensedTable'
import { DATE, LIMIT, SectionTable } from '@/components/Shared/SectionTable'
import { useCustomFields } from '@/hooks/queries'
import { useOrders } from '@/hooks/queries/orders'
import { useDataTableQueryState } from '@/hooks/useDataTableQueryState'
import { schemas } from '@polar-sh/client'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Text,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { TextCursorInput } from '@polar-sh/orbit/icons'
import { type ReactNode, useState } from 'react'
import CustomFieldValue from './CustomFieldValue'

type Order = schemas['Order']

const FIELDS_SHOWN = 3
const ALL = 'all'

// Renewals repeat the answers of the order that started the subscription.
const FIRST_ORDERS = ['purchase', 'subscription_create'] as const

// Every answer of one purchase, in full, lined up with the row's first column.
const Answers = ({
  order,
  customFields,
}: {
  order: Order
  customFields: schemas['CustomField'][]
}) => (
  <Box gap="l" paddingHorizontal="m" paddingVertical="s">
    <CondensedTableExpanderCell />
    <Box flexDirection="column" rowGap="s" flexGrow={1} minWidth={0}>
      {customFields.map((customField) => (
        <Box key={customField.id} gap="l">
          <Box display="block" width={240} flexShrink={0}>
            <Text color="muted">{customField.name}</Text>
          </Box>
          <Box display="block" flexGrow={1} minWidth={0}>
            <Text>
              <CustomFieldValue
                field={customField}
                value={order.custom_field_data?.[customField.slug]}
              />
            </Text>
          </Box>
        </Box>
      ))}
    </Box>
  </Box>
)

export const CustomFieldResponses = ({
  organization,
  titleSlot,
}: {
  organization: schemas['Organization']
  titleSlot: ReactNode
}) => {
  const { pagination, setPagination, resetPage } = useDataTableQueryState()
  const [productIds, setProductIds] = useState<string[]>([])
  // A versioned product is one row per version, all sharing an external ID.
  const acrossVersions =
    organization.feature_settings?.config_as_code_enabled ?? false
  const [question, setQuestion] = useState(ALL)
  const [expandedId, setExpandedId] = useState<string>()
  const fields = useCustomFields(organization.id, {
    catalog_status: 'live',
    sorting: ['name'],
    limit: 100,
  })
  const allFields = fields.data?.items ?? []
  const asked = allFields.find((customField) => customField.id === question)
  const customFields = asked ? [asked] : allFields
  const slugs = customFields.map((customField) => customField.slug)
  const filters = {
    custom_field_slug: slugs,
    billing_reason: [...FIRST_ORDERS],
    ...(productIds.length > 0 &&
      (acrossVersions
        ? { external_product_id: productIds }
        : { product_id: productIds })),
  }
  const orders = useOrders(slugs.length > 0 ? organization.id : undefined, {
    ...filters,
    page: pagination.pageIndex + 1,
    limit: LIMIT,
  })
  const rows = orders.data?.items ?? []

  const columns: CondensedTableColumn<Order>[] = [
    {
      id: 'customer',
      header: 'Customer',
      meta: { grow: 2, minWidth: 140, skeleton: [140, 110, 160] },
      cell: ({ row }) => (
        <CustomerEntityLink
          organization={organization}
          customer={row.original.customer}
        />
      ),
    },
    {
      id: 'product',
      header: 'Product',
      meta: { grow: 1, minWidth: 110, skeleton: [96, 120] },
      cell: ({ row: { original: order } }) =>
        order.product ? (
          <ProductEntityLink
            organization={organization}
            product={order.product}
          />
        ) : (
          <Text color="muted">—</Text>
        ),
    },
    {
      id: 'order',
      header: 'Order',
      meta: { grow: 1, minWidth: 110, skeleton: [96, 110] },
      cell: ({ row }) => (
        <OrderEntityLink
          organization={organization}
          orderId={row.original.id}
          order={row.original}
        />
      ),
    },
    {
      id: 'date',
      header: 'Date',
      meta: { ...DATE, skeleton: [88] },
      cell: ({ row }) => (
        <EventTimestamp timestamp={row.original.created_at} focusable={false} />
      ),
    },
    ...customFields
      .slice(0, FIELDS_SHOWN)
      .map((customField): CondensedTableColumn<Order> => ({
        id: customField.id,
        header: customField.name,
        meta: { grow: 2, minWidth: 110, skeleton: [96, 64, 120] },
        cell: ({ row }) => {
          const value = row.original.custom_field_data?.[customField.slug]
          return value === undefined || value === null || value === '' ? (
            <Text color="muted">—</Text>
          ) : (
            <Text truncate>
              {customField.type === 'text' ? (
                String(value)
              ) : (
                <CustomFieldValue field={customField} value={value} />
              )}
            </Text>
          )
        },
      })),
  ]

  return (
    <SectionTable
      title="Responses"
      titleSlot={titleSlot}
      aside={
        allFields.length > 0 && (
          <Box alignItems="center" gap="s">
            <Select
              value={asked ? asked.id : ALL}
              onValueChange={(value) => {
                setQuestion(value)
                resetPage()
              }}
            >
              <SelectTrigger aria-label="Question">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All questions</SelectItem>
                {allFields.map((customField) => (
                  <SelectItem key={customField.id} value={customField.id}>
                    {customField.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Box display="block" width={240} flexShrink={0}>
              <ProductSelect
                organization={organization}
                value={productIds}
                onChange={(value) => {
                  setProductIds(value)
                  resetPage()
                }}
                includeArchived
                filterByExternalId={acrossVersions}
              />
            </Box>
          </Box>
        )
      }
      columns={columns}
      rows={rows}
      getRowId={(order) => order.id}
      expansion={{
        isExpanded: (order) => order.id === expandedId,
        onToggle: (order) =>
          setExpandedId((id) => (id === order.id ? undefined : order.id)),
        render: (order) => <Answers order={order} customFields={allFields} />,
      }}
      isLoading={fields.isLoading || orders.isLoading}
      pagination={{
        page: pagination.pageIndex + 1,
        totalPages: orders.data?.pagination.max_page ?? 1,
        onPageChange: (page) =>
          setPagination({ ...pagination, pageIndex: page - 1 }),
      }}
      empty={
        fields.isError || orders.isError ? (
          <CondensedTableEmpty
            icon={TextCursorInput}
            title="Responses failed to load"
          />
        ) : productIds.length > 0 || asked ? (
          <CondensedTableEmpty
            icon={TextCursorInput}
            title="No responses match"
          />
        ) : (
          <CondensedTableEmpty
            icon={TextCursorInput}
            title="No responses yet"
            description="Responses show up once a customer fills in a custom field at checkout."
          />
        )
      }
    />
  )
}
