'use client'

import { formatDay } from '@/components/Events/timestampFormat'
import { StatusLabel } from '@/components/Shared/StatusIcon'
import { useOutdatedSubscriptions } from '@/hooks/queries/catalogs'
import { schemas } from '@polar-sh/client'
import { ChevronLeft, ChevronRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { type ReactNode, useState } from 'react'

export type ListedOutcome = Exclude<
  schemas['OutdatedSubscriptionOutcome'],
  'already_switching'
>

const PAGE_SIZE = 5
const ROW_HEIGHT = 36
const muted = 'dark:text-polar-500 text-gray-500'

const Line = ({
  children,
  product,
  when,
  divided = false,
}: {
  children: ReactNode
  product?: ReactNode
  when?: ReactNode
  divided?: boolean
}) => (
  <div
    className={`relative flex items-center gap-4 ${divided ? 'dark:after:bg-polar-800 after:absolute after:inset-x-0 after:bottom-0 after:h-px after:bg-gray-100 last:after:hidden' : ''}`}
    style={{ minHeight: ROW_HEIGHT }}
  >
    <div className="min-w-0 flex-[2] truncate">{children}</div>
    <div className={`min-w-0 flex-1 truncate ${muted}`}>{product}</div>
    <div className="flex w-36 shrink-0 items-center">{when}</div>
  </div>
)

const When = ({
  outcome,
  subscription,
}: {
  outcome: ListedOutcome
  subscription: schemas['Subscription']
}) => {
  if (outcome === 'canceling') {
    return (
      <StatusLabel
        shape="cross"
        muted
        label={formatDay(new Date(subscription.current_period_end ?? ''))}
        description="Ends here, on its current version."
      />
    )
  }
  if (outcome === 'changing') {
    const appliesAt =
      subscription.pending_update?.applies_at ?? subscription.current_period_end
    return (
      <StatusLabel
        shape="tilde"
        muted
        label={formatDay(new Date(appliesAt ?? ''))}
        description="Its scheduled change applies here instead."
      />
    )
  }
  if (outcome === 'past_due') {
    return (
      <StatusLabel
        shape="alert"
        tone="yellow"
        muted
        label="Past due"
        description="Can migrate once its payment goes through."
      />
    )
  }
  if (outcome === 'paused') {
    return (
      <StatusLabel
        shape="paused"
        muted
        label="Paused"
        description="Can migrate once it resumes."
      />
    )
  }
  return (
    <StatusLabel
      shape="empty"
      tone="blue"
      label={formatDay(new Date(subscription.current_period_end ?? ''))}
      description="Switches to the current version at this renewal."
    />
  )
}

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
    className="dark:hover:bg-polar-800 rounded-md p-1 transition-[background-color,transform] duration-150 ease-out hover:bg-gray-100 active:scale-[0.97] disabled:pointer-events-none disabled:opacity-30"
  >
    {children}
  </button>
)

export const OutdatedTable = ({
  organization,
  outcome,
}: {
  organization: schemas['Organization']
  outcome: ListedOutcome
}) => {
  const [page, setPage] = useState(1)
  const { data, isLoadingError, isPlaceholderData } = useOutdatedSubscriptions(
    organization.id,
    outcome,
    page,
    PAGE_SIZE,
  )
  const maxPage = data?.pagination.max_page ?? 1
  const total = data?.pagination.total_count ?? 0

  let rows: ReactNode
  if (isLoadingError) {
    rows = (
      <Line>
        <span className={muted}>Could not load them</span>
      </Line>
    )
  } else if (!data) {
    rows = [140, 110, 160].map((width) => (
      <Line key={width} divided>
        <div
          aria-busy="true"
          className="dark:bg-polar-800 h-3 animate-pulse rounded-sm bg-gray-100"
          style={{ width }}
        />
      </Line>
    ))
  } else {
    rows = data.items.map((subscription) => (
      <Line
        key={subscription.id}
        divided
        product={subscription.product.name}
        when={<When outcome={outcome} subscription={subscription} />}
      >
        <Link
          href={`/dashboard/${organization.slug}/sales/subscriptions/${subscription.id}`}
          className="decoration-current/30 underline-offset-4 hover:underline"
        >
          {subscription.customer.name || subscription.customer.email}
        </Link>
      </Line>
    ))
  }

  return (
    <div className="flex flex-col text-sm">
      <div
        className={`flex flex-col transition-opacity duration-150 ease-out ${isPlaceholderData ? 'opacity-50' : ''}`}
        style={{ minHeight: maxPage > 1 ? PAGE_SIZE * ROW_HEIGHT : undefined }}
      >
        {rows}
      </div>
      {maxPage > 1 ? (
        <div
          className="flex items-center justify-between"
          style={{ minHeight: ROW_HEIGHT }}
        >
          <span className={`${muted} tabular-nums`}>
            {((page - 1) * PAGE_SIZE + 1).toLocaleString()}–
            {Math.min(page * PAGE_SIZE, total).toLocaleString()} of{' '}
            {total.toLocaleString()}
          </span>
          <div className="-mr-1 flex items-center gap-1">
            <PageButton
              label="Previous page"
              disabled={page <= 1}
              onClick={() => setPage(page - 1)}
            >
              <ChevronLeft size={16} />
            </PageButton>
            <PageButton
              label="Next page"
              disabled={page >= maxPage}
              onClick={() => setPage(page + 1)}
            >
              <ChevronRight size={16} />
            </PageButton>
          </div>
        </div>
      ) : null}
    </div>
  )
}
