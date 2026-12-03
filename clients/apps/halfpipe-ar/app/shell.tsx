import Link from 'next/link'
import type { ReactNode } from 'react'
import { currentPeriod, formatDate } from '../lib/billing'
import { getOrganization, ORGANIZATION_ID } from '../lib/polar'
import { load, type ApiCall, type Invoice, type Schedule } from '../lib/store'
import { resetDemo } from './actions'
import { SubmitButton } from './submit-button'

const USER = { name: 'Tony Stock', initials: 'TS' }

// The app chrome: sidebar nav and the Polar API log
type Section = 'ar' | 'usage' | 'meters'

export async function Shell({
  section = 'ar',
  activeId,
  sidebar,
  children,
}: {
  section?: Section
  activeId?: string
  sidebar?: ReactNode
  children: ReactNode
}) {
  const organization = process.env.POLAR_ACCESS_TOKEN
    ? await getOrganization()
    : null
  if (!organization) return <Setup />

  const { schedules, invoices, apiLog } = await load()

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <Logo />
          Halfpipe
        </div>
        <nav className="nav">
          {SECTIONS.map((s) => (
            <div key={s.section} className="nav-group">
              <Link
                href={s.href}
                className="nav-item"
                aria-current={s.section === section ? 'page' : undefined}
              >
                {s.icon}
                {s.label}
              </Link>
              {s.section === section &&
                (sidebar ?? (
                  <ScheduleNav
                    schedules={schedules}
                    invoices={invoices}
                    activeId={activeId}
                  />
                ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-footer">
          <form action={resetDemo}>
            <SubmitButton className="ghost small">Reset demo</SubmitButton>
          </form>
          <div className="user">
            <span className="avatar">{USER.initials}</span>
            <div className="user-text">
              <span>{USER.name}</span>
              <span className="muted small">{organization.name}</span>
            </div>
          </div>
        </div>
      </aside>

      <main className="main">{children}</main>

      <ApiLog calls={apiLog} />
    </div>
  )
}

function ScheduleNav({
  schedules,
  invoices,
  activeId,
}: {
  schedules: Schedule[]
  invoices: Invoice[]
  activeId?: string
}) {
  return (
    <div className="subnav">
      {schedules.map((schedule) => (
        <Link
          key={schedule.id}
          href={`/schedules/${schedule.id}`}
          className="subnav-item"
          aria-current={schedule.id === activeId ? 'page' : undefined}
        >
          <span>{schedule.clientName}</span>
          <span className="muted small">
            Next invoice {formatDate(currentPeriod(schedule, invoices).end)}
          </span>
        </Link>
      ))}
      <Link href="/schedules/new" className="subnav-item subnav-add">
        + New schedule
      </Link>
    </div>
  )
}

const icon = (d: string) => (
  <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden>
    <path
      d={d}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
)

const SECTIONS: {
  section: Section
  href: string
  label: string
  icon: ReactNode
}[] = [
  {
    section: 'ar',
    href: '/',
    label: 'Receivables',
    icon: icon(
      'M3 2.5h10v11l-2-1.2-1.5 1.2L8 12.3l-1.5 1.2L5 12.3l-2 1.2zM5.5 5.5h5M5.5 8h5',
    ),
  },
  {
    section: 'usage',
    href: '/usage',
    label: 'Usage',
    icon: icon('M2.5 13.5h11M4.5 11V7.5M8 11V3.5M11.5 11V6'),
  },
  {
    section: 'meters',
    href: '/meters',
    label: 'Meters',
    icon: icon('M2.5 10a5.5 5.5 0 0 1 11 0M8 10l2.5-3M2.5 13h11'),
  },
]

function Logo() {
  return (
    <svg className="logo" viewBox="0 0 24 24" aria-hidden>
      <rect width="24" height="24" rx="6" fill="currentColor" />
      <path
        d="M6.5 7v4.5a5.5 5.5 0 0 0 11 0V7"
        fill="none"
        stroke="var(--accent)"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </svg>
  )
}

function Setup() {
  return (
    <main className="setup card">
      <h1>Connect Polar</h1>
      <p className="muted">
        Halfpipe couldn&apos;t reach organization <code>{ORGANIZATION_ID}</code>
        . Create an organization access token for it on your local Polar and add
        it to <code>.env.local</code>:
      </p>
      <pre>
        POLAR_ACCESS_TOKEN=polar_oat_...{'\n'}
        POLAR_BASE_URL=http://127.0.0.1:8000
      </pre>
      <p className="muted small">
        The token needs the customers, events and meters scopes. Restart{' '}
        <code>pnpm dev</code> after editing the file.
      </p>
    </main>
  )
}

function ApiLog({ calls }: { calls: ApiCall[] }) {
  return (
    <aside className="apilog">
      <div className="apilog-header">
        <h2>Halfpipe → Polar</h2>
        <p className="small">API calls made on behalf of Northstar</p>
      </div>
      <ol className="calls">
        {calls.map((call) => (
          <li key={`${call.at}-${call.path}-${call.detail}`} className="call">
            <details>
              <summary>
                <span className="call-line">
                  <span className={`method ${call.ok ? '' : 'failed'}`}>
                    {call.method}
                  </span>
                  <code>{call.path}</code>
                </span>
                <span className="call-detail">{call.detail}</span>
              </summary>
              {call.curl && <pre>{call.curl}</pre>}
            </details>
          </li>
        ))}
        {calls.length === 0 && (
          <li className="call-detail">Nothing sent yet.</li>
        )}
      </ol>
    </aside>
  )
}
