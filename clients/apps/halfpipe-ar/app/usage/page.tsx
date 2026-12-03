import Link from 'next/link'
import { METER_KEYS, METERS, type MeterKey } from '../../lib/meters'
import { meterQuantities, recentMeterEvents } from '../../lib/polar'
import { load } from '../../lib/store'
import { Shell } from '../shell'

export const dynamic = 'force-dynamic'

const DAY = 86_400_000

const RANGES = {
  '24h': { ms: DAY, interval: 'hour', label: 'previous 24 hours' },
  '7d': { ms: 7 * DAY, interval: 'day', label: 'previous 7 days' },
  '30d': { ms: 30 * DAY, interval: 'day', label: 'previous 30 days' },
  '90d': { ms: 90 * DAY, interval: 'day', label: 'previous 90 days' },
  '12m': { ms: 365 * DAY, interval: 'month', label: 'previous 12 months' },
} as const

type Range = keyof typeof RANGES

const number = (value: number) =>
  new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(value)

const tick = (timestamp: string, range: Range) =>
  new Date(timestamp).toLocaleString('en-US', {
    timeZone: 'UTC',
    ...(range === '24h'
      ? { hour: 'numeric' }
      : range === '12m'
        ? { month: 'short' }
        : { month: 'short', day: '2-digit' }),
  })

const curl = (event: {
  name: string
  external_customer_id: string | null
  timestamp: string
  metadata: object
}) => {
  const body = {
    events: [
      {
        name: event.name,
        external_customer_id: event.external_customer_id,
        timestamp: event.timestamp,
        ...(Object.keys(event.metadata).length
          ? { metadata: event.metadata }
          : {}),
      },
    ],
  }
  return [
    `curl -X POST ${process.env.POLAR_BASE_URL ?? 'http://127.0.0.1:8000'}/v1/events/ingest \\`,
    `  -H "Authorization: Bearer $POLAR_ACCESS_TOKEN" \\`,
    `  -H "Content-Type: application/json" \\`,
    `  -d '${JSON.stringify(body, null, 2)}'`,
  ].join('\n')
}

const describe = (key: MeterKey) => {
  const { aggregation, event } = METERS[key]
  return aggregation.func === 'count'
    ? `Counts ${event} events`
    : `Sum of ${aggregation.property} on ${event} events`
}

export default async function UsagePage({
  searchParams,
}: {
  searchParams: Promise<{ meter?: string; range?: string }>
}) {
  const params = await searchParams
  const meter = METER_KEYS.find((key) => key === params.meter) ?? METER_KEYS[0]
  const range = (
    params.range && params.range in RANGES ? params.range : '30d'
  ) as Range
  const href = (m: MeterKey, r: Range) => `/usage?meter=${m}&range=${r}`

  return (
    <Shell
      sidebar={
        <aside className="sidebar">
          <div className="sidebar-header">
            <h2>Meters</h2>
          </div>
          <nav className="schedules">
            {METER_KEYS.map((key) => (
              <Link
                key={key}
                href={href(key, range)}
                className="schedule-link"
                aria-current={key === meter ? 'page' : undefined}
              >
                <span>{METERS[key].name}</span>
                <span className="muted small">
                  {METERS[key].aggregation.func === 'count' ? 'Count' : 'Sum'}{' '}
                  of {METERS[key].unit}
                </span>
              </Link>
            ))}
          </nav>
        </aside>
      }
    >
      <MeterUsage meter={meter} range={range} href={href} />
    </Shell>
  )
}

async function MeterUsage({
  meter,
  range,
  href,
}: {
  meter: MeterKey
  range: Range
  href: (m: MeterKey, r: Range) => string
}) {
  const { ms, interval, label } = RANGES[range]
  const end = new Date()
  const start = new Date(end.getTime() - ms)
  const { schedules } = await load()

  const [current, previous, customers, events] = await Promise.all([
    meterQuantities(meter, start, end, interval),
    meterQuantities(meter, new Date(start.getTime() - ms), start, interval),
    Promise.all(
      schedules.map(async (schedule) => ({
        schedule,
        total: (
          await meterQuantities(
            meter,
            start,
            end,
            interval,
            schedule.externalCustomerId,
          )
        ).total,
      })),
    ),
    recentMeterEvents(meter),
  ])
  const clientName = (externalId: string | null) =>
    schedules.find((s) => s.externalCustomerId === externalId)?.clientName ??
    externalId ??
    '—'

  const { unit } = METERS[meter]
  const peak = Math.max(...current.quantities.map((q) => q.quantity), 0)
  const change = previous.total
    ? ((current.total - previous.total) / previous.total) * 100
    : null
  const ticks = current.quantities.filter(
    (_, i, all) => i % Math.ceil(all.length / 6) === 0,
  )

  return (
    <section className="stack">
      <div>
        <h1>{METERS[meter].name}</h1>
        <p className="muted">{describe(meter)}</p>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="total">
            <span className="muted small">Usage</span>
            <div>
              <strong>{number(current.total)}</strong>{' '}
              <span className="muted">{unit}</span>
            </div>
            <span className="muted small">
              {change === null
                ? `Nothing in the ${label}`
                : `${change >= 0 ? '↑' : '↓'} ${number(Math.abs(change))}% vs ${label}`}
            </span>
          </div>
          <nav className="ranges">
            {(Object.keys(RANGES) as Range[]).map((r) => (
              <Link
                key={r}
                href={href(meter, r)}
                aria-current={r === range ? 'page' : undefined}
              >
                {r}
              </Link>
            ))}
          </nav>
        </div>
        <div className="chart">
          {current.quantities.map((q) => (
            <span
              key={q.timestamp}
              title={`${tick(q.timestamp, range)}: ${number(q.quantity)} ${unit}`}
              style={{ height: `${peak ? (q.quantity / peak) * 100 : 0}%` }}
            />
          ))}
        </div>
        <div className="chart-axis muted small">
          {ticks.map((q) => (
            <span key={q.timestamp}>{tick(q.timestamp, range)}</span>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h2>Top customers</h2>
        </div>
        {customers.length > 0 ? (
          <table className="periods">
            <thead>
              <tr>
                <th>Customer</th>
                <th>Polar customer</th>
                <th className="amount">Consumed</th>
                <th className="amount">Share</th>
              </tr>
            </thead>
            <tbody>
              {customers
                .sort((a, b) => b.total - a.total)
                .map(({ schedule, total }) => (
                  <tr key={schedule.id}>
                    <td>
                      <Link href={`/schedules/${schedule.id}`}>
                        {schedule.clientName}
                      </Link>
                    </td>
                    <td>
                      <code>{schedule.externalCustomerId}</code>
                    </td>
                    <td className="amount">
                      {number(total)} {unit}
                    </td>
                    <td className="amount">
                      {current.total
                        ? `${number((total / current.total) * 100)}%`
                        : '—'}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        ) : (
          <p className="muted small empty">No customers yet.</p>
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <h2>Recent events</h2>
        </div>
        {events.length > 0 ? (
          <ul className="events">
            {events.map((event) => (
              <li key={event.id}>
                <details className="event">
                  <summary>
                    <span>
                      {new Date(event.timestamp).toLocaleString('en-US', {
                        timeZone: 'UTC',
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </span>
                    <code>{event.name}</code>
                    <span>{clientName(event.external_customer_id)}</span>
                    <span className="muted">
                      {Object.entries(event.metadata)
                        .map(([k, v]) => `${k}: ${v}`)
                        .join(', ') || '—'}
                    </span>
                  </summary>
                  <pre>{curl(event)}</pre>
                </details>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted small empty">
            No events yet. Events this meter counts show up as they arrive.
          </p>
        )}
      </div>
    </section>
  )
}
