import Link from 'next/link'
import type { ReactNode } from 'react'
import { currentPeriod, formatDate } from '../lib/billing'
import { getOrganization, ORGANIZATION_ID } from '../lib/polar'
import { load, type ApiCall } from '../lib/store'
import { resetDemo } from './actions'
import { SubmitButton } from './submit-button'

const USER = { name: 'Tony Stock', initials: 'TS' }

// The app chrome: top bar, schedule list and the Polar API log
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
    <>
      <TopBar business={organization.name} section={section} />
      <div className="shell">
        {sidebar ?? (
          <aside className="sidebar">
            <div className="sidebar-header">
              <h2>Billing schedules</h2>
              <Link href="/schedules/new" className="button secondary small">
                New
              </Link>
            </div>
            <nav className="schedules">
              {schedules.map((schedule) => (
                <Link
                  key={schedule.id}
                  href={`/schedules/${schedule.id}`}
                  className="schedule-link"
                  aria-current={schedule.id === activeId ? 'page' : undefined}
                >
                  <span>{schedule.clientName}</span>
                  <span className="muted small">
                    Next invoice{' '}
                    {formatDate(currentPeriod(schedule, invoices).end)}
                  </span>
                </Link>
              ))}
              {schedules.length === 0 && (
                <p className="muted small">No schedules yet.</p>
              )}
            </nav>
            <form action={resetDemo} className="reset">
              <SubmitButton className="ghost small">Reset demo</SubmitButton>
            </form>
          </aside>
        )}

        <main className="main">{children}</main>

        <ApiLog calls={apiLog} />
      </div>
    </>
  )
}

const SECTIONS: { section: Section; href: string; label: string }[] = [
  { section: 'ar', href: '/', label: 'AR' },
  { section: 'usage', href: '/usage', label: 'Usage' },
  { section: 'meters', href: '/meters', label: 'Meters' },
]

function TopBar({ business, section }: { business: string; section: Section }) {
  return (
    <header className="topbar">
      <div className="brand">
        <span className="logo" aria-hidden />
        Halfpipe
      </div>
      <nav className="nav">
        {SECTIONS.map((s) => (
          <Link
            key={s.section}
            href={s.href}
            aria-current={s.section === section ? 'page' : undefined}
          >
            {s.label}
          </Link>
        ))}
      </nav>
      <div className="user">
        <div className="user-text">
          <span>{USER.name}</span>
          <span className="muted small">{business}</span>
        </div>
        <span className="avatar">{USER.initials}</span>
      </div>
    </header>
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
