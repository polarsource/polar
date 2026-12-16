'use client'

import { formatDay } from '@/components/Events/timestampFormat'
import { StatusLabel } from '@/components/Shared/StatusIcon'
import { useProduct } from '@/hooks/queries/products'
import { useSubscriptions } from '@/hooks/queries/subscriptions'
import { schemas } from '@polar-sh/client'
import { ChevronLeft, ChevronRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { type ReactNode, useState } from 'react'

const PAGE_SIZE = 10

export const STARTED_WIDTH = 172
export const STATUS_WIDTH = 184
// Plus the gap-4 it spans, so the customer lines up with Started and Moved to.
const SPAN_BASIS = STARTED_WIDTH + 16

const muted = 'dark:text-polar-500 text-gray-500'

const Line = ({
  children,
  product,
  status,
  divided = false,
}: {
  children: ReactNode
  product?: ReactNode
  status?: ReactNode
  divided?: boolean
}) => (
  <div
    className={`relative flex min-h-9 items-center gap-4 px-3 ${divided ? 'dark:after:bg-polar-800 after:absolute after:right-3 after:bottom-0 after:left-11 after:h-px after:bg-gray-100 last:after:hidden' : ''}`}
  >
    <div className="w-4 shrink-0" />
    <div className="min-w-0 truncate" style={{ flex: `2 1 ${SPAN_BASIS}px` }}>
      {children}
    </div>
    <div className={`min-w-28 flex-1 basis-0 truncate ${muted}`}>{product}</div>
    <div className="flex shrink-0 items-center" style={{ width: STATUS_WIDTH }}>
      {status}
    </div>
  </div>
)

const PageButton = ({
  label,
  disabled,
  onClick,
  children,
}: {
  label: string
  disabled: boolean
  onClick: () => void
  children: ReactNode
}) => (
  <button
    type="button"
    aria-label={label}
    disabled={disabled}
    onClick={onClick}
    className="dark:hover:bg-polar-800 rounded-md p-1 transition-colors duration-150 ease-out hover:bg-gray-100 disabled:pointer-events-none disabled:opacity-30"
  >
    {children}
  </button>
)

const Row = ({
  organization,
  subscription,
  migrationId,
}: {
  organization: schemas['Organization']
  subscription: schemas['Subscription']
  migrationId: string
}) => {
  const pending =
    subscription.pending_update?.catalog_migration_id === migrationId
      ? subscription.pending_update
      : null
  const willRenew =
    (subscription.status === 'active' || subscription.status === 'trialing') &&
    !subscription.cancel_at_period_end &&
    !subscription.pause_at_period_end &&
    !subscription.ends_at
  const switchesTo = pending && willRenew ? pending.product_id : null
  const { data: target } = useProduct(switchesTo)
  return (
    <Line
      divided
      product={switchesTo ? target?.name : subscription.product.name}
      status={
        pending && !willRenew ? (
          <StatusLabel
            shape="cross"
            muted
            label="Won't switch"
            description="It ends or pauses before its renewal."
          />
        ) : pending ? (
          <StatusLabel
            shape="empty"
            tone="blue"
            label={formatDay(new Date(pending.applies_at))}
            description="Switches at this renewal."
          />
        ) : (
          <StatusLabel shape="check" tone="green" muted label="Switched" />
        )
      }
    >
      <Link
        href={`/dashboard/${organization.slug}/sales/subscriptions/${subscription.id}`}
        className="decoration-current/30 underline-offset-4 hover:underline"
      >
        {subscription.customer.name || subscription.customer.email}
      </Link>
    </Line>
  )
}

const Rows = ({
  organization,
  migration,
  data,
  isLoadingError,
}: {
  organization: schemas['Organization']
  migration: schemas['CatalogMigration']
  data: schemas['ListResource_Subscription_'] | undefined
  isLoadingError: boolean
}) => {
  if (isLoadingError) {
    return (
      <Line>
        <span className={muted}>Could not load the subscriptions</span>
      </Line>
    )
  }
  if (!data) {
    return [140, 110, 160].map((width) => (
      <Line key={width}>
        <div
          aria-busy="true"
          className="dark:bg-polar-800 h-3 animate-pulse rounded-sm bg-gray-100"
          style={{ width }}
        />
      </Line>
    ))
  }
  if (!data.items.length) {
    return (
      <Line>
        <span className={muted}>No subscriptions follow this migration</span>
      </Line>
    )
  }
  return data.items.map((subscription) => (
    <Row
      key={subscription.id}
      organization={organization}
      subscription={subscription}
      migrationId={migration.id}
    />
  ))
}

const Pager = ({
  page,
  maxPage,
  total,
  onPageChange,
}: {
  page: number
  maxPage: number
  total: number
  onPageChange: (page: number) => void
}) => {
  const first = (page - 1) * PAGE_SIZE + 1
  const last = Math.min(page * PAGE_SIZE, total)
  return (
    <Line
      status={
        <div className="-mr-1 flex flex-1 items-center justify-end gap-1">
          <PageButton
            label="Previous page"
            disabled={page <= 1}
            onClick={() => onPageChange(page - 1)}
          >
            <ChevronLeft size={16} />
          </PageButton>
          <PageButton
            label="Next page"
            disabled={page >= maxPage}
            onClick={() => onPageChange(page + 1)}
          >
            <ChevronRight size={16} />
          </PageButton>
        </div>
      }
    >
      <span className={`${muted} tabular-nums`}>
        {first.toLocaleString()}–{last.toLocaleString()} of{' '}
        {total.toLocaleString()}
      </span>
    </Line>
  )
}

export const MigrationSubscriptions = ({
  organization,
  migration,
}: {
  organization: schemas['Organization']
  migration: schemas['CatalogMigration']
}) => {
  const [page, setPage] = useState(1)
  const { data, isLoadingError } = useSubscriptions(organization.id, {
    catalog_migration_id: migration.id,
    page,
    limit: PAGE_SIZE,
  })
  const maxPage = data?.pagination.max_page ?? 1

  return (
    <div className="flex flex-col text-sm">
      <Rows
        organization={organization}
        migration={migration}
        data={data}
        isLoadingError={isLoadingError}
      />
      {maxPage > 1 ? (
        <Pager
          page={page}
          maxPage={maxPage}
          total={data?.pagination.total_count ?? 0}
          onPageChange={setPage}
        />
      ) : null}
    </div>
  )
}
