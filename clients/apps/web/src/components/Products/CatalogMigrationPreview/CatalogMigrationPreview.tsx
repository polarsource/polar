'use client'

import { schemas } from '@polar-sh/client'
import { Alert } from '@polar-sh/orbit'
import { ChevronRight } from '@polar-sh/orbit/icons'
import { type ReactNode, useState } from 'react'
import { type ListedOutcome, OutdatedTable } from './OutdatedTable'

const plural = (count: number, noun: string) =>
  `${count.toLocaleString()} ${noun}${count === 1 ? '' : 's'}`

const muted = 'dark:text-polar-500 text-gray-500'

type Row = {
  outcome: ListedOutcome | null
  label: string
  count: number
  value: string
  migrating: boolean
}

const rowsFor = (summary: schemas['CatalogOutdatedSummary']): Row[] =>
  (
    [
      {
        outcome: 'switch_at_renewal',
        label: 'Next renewal',
        count: summary.subscriptions_count,
        value: `${plural(summary.subscriptions_count, 'subscription')} will switch on ${summary.subscriptions_count === 1 ? 'its' : 'their'} next cycle`,
        migrating: true,
      },
      {
        outcome: null,
        label: 'Immediately',
        count: summary.customers_count,
        value: `${plural(summary.customers_count, 'customer')} with a meter balance not tied to a subscription`,
        migrating: true,
      },
      {
        outcome: 'canceling',
        label: 'Canceling',
        count: summary.canceling_subscriptions_count,
        value: `${plural(summary.canceling_subscriptions_count, 'subscription')} canceling at period end`,
        migrating: false,
      },
      {
        outcome: 'changing',
        label: 'Scheduled changes',
        count: summary.changing_subscriptions_count,
        value: `${plural(summary.changing_subscriptions_count, 'subscription')} with scheduled changes`,
        migrating: false,
      },
      {
        outcome: 'past_due',
        label: 'Past due',
        count: summary.past_due_subscriptions_count,
        value: `${plural(summary.past_due_subscriptions_count, 'subscription')} with a failed payment`,
        migrating: false,
      },
      {
        outcome: 'paused',
        label: 'Paused',
        count: summary.paused_subscriptions_count,
        value: `${plural(summary.paused_subscriptions_count, 'subscription')} on pause`,
        migrating: false,
      },
    ] satisfies Row[]
  ).filter((row) => row.count > 0)

const Groups = ({
  rows,
  renderRow,
}: {
  rows: Row[]
  renderRow: (row: Row) => ReactNode
}) => (
  <div className="flex flex-col gap-5 text-sm">
    {[
      { title: 'Migrating', rows: rows.filter((row) => row.migrating) },
      { title: 'Not migrating', rows: rows.filter((row) => !row.migrating) },
    ]
      .filter((group) => group.rows.length > 0)
      .map((group) => (
        <div key={group.title} className="flex flex-col gap-1">
          <span className="font-medium">{group.title}</span>
          {group.rows.map(renderRow)}
        </div>
      ))}
  </div>
)

const ExpandPreview = ({
  organization,
  rows,
}: {
  organization: schemas['Organization']
  rows: Row[]
}) => {
  const [open, setOpen] = useState<ListedOutcome | null>(null)
  const [mounted, setMounted] = useState<ListedOutcome | null>(null)
  return (
    <Groups
      rows={rows}
      renderRow={(row) => {
        const outcome = row.outcome
        if (outcome === null) {
          return (
            <div key={row.label} className="flex items-center gap-6 py-1.5">
              <span className={`w-32 shrink-0 ${muted}`}>{row.label}</span>
              <span className="flex-1">{row.value}</span>
            </div>
          )
        }
        const isOpen = open === outcome
        return (
          <div key={outcome} className="flex flex-col">
            <button
              type="button"
              aria-expanded={isOpen}
              onClick={() => {
                setOpen(isOpen ? null : outcome)
                if (!isOpen) setMounted(outcome)
              }}
              className="dark:hover:bg-polar-800 -mx-2 flex items-center gap-6 rounded-lg px-2 py-1.5 text-left transition-[background-color,transform] duration-150 ease-out hover:bg-gray-50 active:scale-[0.99]"
            >
              <span className={`w-32 shrink-0 ${muted}`}>{row.label}</span>
              <span className={`flex-1 ${row.migrating ? '' : muted}`}>
                {row.value}
              </span>
              <ChevronRight
                size={16}
                className={`shrink-0 text-gray-400 transition-transform duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] ${isOpen ? 'rotate-90' : ''}`}
              />
            </button>
            <div
              inert={!isOpen}
              className="grid transition-[grid-template-rows,opacity] duration-200 ease-[cubic-bezier(0.23,1,0.32,1)]"
              style={{
                gridTemplateRows: isOpen ? '1fr' : '0fr',
                opacity: isOpen ? 1 : 0,
              }}
            >
              <div className="overflow-hidden">
                {mounted === outcome ? (
                  <div className="pt-1 pb-3 pl-38">
                    <OutdatedTable
                      organization={organization}
                      outcome={outcome}
                    />
                  </div>
                ) : null}
              </div>
            </div>
          </div>
        )
      }}
    />
  )
}

export const CatalogMigrationPreview = ({
  organization,
  summary,
}: {
  organization: schemas['Organization']
  summary: schemas['CatalogOutdatedSummary']
}) => (
  <div className="flex flex-col gap-6">
    <ExpandPreview organization={organization} rows={rowsFor(summary)} />
    {summary.subscriptions_count > 0 ? (
      <Alert title="Customers aren't emailed, so let them know first if their price changes." />
    ) : null}
  </div>
)
