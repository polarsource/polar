import { notFound } from 'next/navigation'
import {
  buildLines,
  closedPeriods,
  currentPeriod,
  formatDate,
  formatMoney,
  sum,
} from '../../../lib/billing'
import { METER_KEYS, METERS } from '../../../lib/meters'
import { getQuantities } from '../../../lib/polar'
import { load, type Invoice, type Schedule } from '../../../lib/store'
import {
  backfillUsage,
  invoicePeriod,
  runBilling,
  sendLiveUsage,
} from '../../actions'
import { Shell } from '../../shell'
import { Counter } from '../../counter'
import { SubmitButton } from '../../submit-button'
import { UsageLoop } from '../../usage-loop'

export const dynamic = 'force-dynamic'

type PeriodStatus = 'invoiced' | 'ready' | 'open'

const STATUS_LABEL: Record<PeriodStatus, string> = {
  invoiced: 'Invoiced',
  ready: 'Ready to invoice',
  open: 'In progress',
}

const number = (value: number) =>
  new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(value)

export default async function SchedulePage({
  params,
}: {
  params: Promise<{ id: string }>
}) {
  const { id } = await params
  const { schedules, invoices } = await load()
  const schedule = schedules.find((s) => s.id === id)
  if (!schedule) notFound()

  return (
    <Shell activeId={schedule.id}>
      <ScheduleDetail
        schedule={schedule}
        invoices={invoices.filter((i) => i.scheduleId === schedule.id)}
      />
    </Shell>
  )
}

async function ScheduleDetail({
  schedule,
  invoices,
}: {
  schedule: Schedule
  invoices: Invoice[]
}) {
  const now = new Date()
  const period = currentPeriod(schedule, now)

  // Every period so far. Invoiced periods use the quantities frozen on the
  // invoice; the rest are read live from Polar.
  const periods = await Promise.all(
    [...closedPeriods(schedule, now), period].map(async (p) => {
      const invoice = invoices.find(
        (i) => i.periodStart === p.start.toISOString(),
      )
      const quantities =
        invoice?.quantities ??
        (await getQuantities(
          schedule.externalCustomerId,
          p.start,
          p.end > now ? now : p.end,
          { log: false },
        ))
      const status: PeriodStatus = invoice
        ? 'invoiced'
        : p.end <= now
          ? 'ready'
          : 'open'
      return { ...p, quantities, invoice, status }
    }),
  )
  const current = periods.at(-1)!.quantities
  const unbilled = periods.filter((p) => p.status === 'ready')
  // Unrounded, so a single API call ($0.0025) visibly moves the total.
  // Invoices still round each line to the cent.
  const projected =
    schedule.baseFee +
    METER_KEYS.reduce(
      (total, key) => total + current[key] * schedule.rates[key],
      0,
    )

  return (
    <section className="stack">
      <div className="detail-header">
        <div>
          <h1>{schedule.clientName}</h1>
          <p className="muted">
            {schedule.clientEmail} · Polar customer{' '}
            <code>{schedule.externalCustomerId}</code>
          </p>
        </div>
        <dl className="terms">
          <div>
            <dt>Platform fee</dt>
            <dd>{formatMoney(schedule.baseFee)}/mo</dd>
          </div>
          <div>
            <dt>API calls</dt>
            <dd>{formatMoney(schedule.rates.api_calls * 1000)} / 1k</dd>
          </div>
          <div>
            <dt>Compute</dt>
            <dd>{formatMoney(schedule.rates.compute_minutes)} / min</dd>
          </div>
        </dl>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2>Current period</h2>
            <p className="muted small">
              {formatDate(period.start)} – {formatDate(period.end)} · in
              progress
            </p>
          </div>
          <div className="projected">
            <span className="muted small">Projected</span>
            <strong>
              <Counter value={projected} decimals={4} currency />
            </strong>
          </div>
        </div>
        <div className="meters">
          {METER_KEYS.map((key) => (
            <div key={key} className="meter">
              <span className="muted small">{METERS[key].name}</span>
              <strong>
                <Counter
                  value={current[key]}
                  decimals={key === 'api_calls' ? 0 : 1}
                />
              </strong>
              <span className="muted small">{METERS[key].unit}</span>
            </div>
          ))}
        </div>
        <div className="actions">
          <span className="muted small">Simulate usage</span>
          <UsageLoop scheduleId={schedule.id} />
          <form action={sendLiveUsage.bind(null, schedule.id, 'api')}>
            <SubmitButton className="secondary small">
              +100 API calls
            </SubmitButton>
          </form>
          <form action={sendLiveUsage.bind(null, schedule.id, 'compute')}>
            <SubmitButton className="secondary small">
              +3 compute jobs
            </SubmitButton>
          </form>
          <form action={backfillUsage.bind(null, schedule.id)}>
            <SubmitButton className="secondary small">
              Backfill since {formatDate(schedule.startDate)}
            </SubmitButton>
          </form>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2>Billing periods</h2>
            <p className="muted small">
              Monthly from {formatDate(schedule.startDate)}. Halfpipe decides
              these boundaries; Polar only answers &ldquo;how much between X and
              Y&rdquo;.
            </p>
          </div>
          <form action={runBilling.bind(null, schedule.id)}>
            <SubmitButton
              className="primary small"
              disabled={unbilled.length === 0}
            >
              {unbilled.length > 1
                ? `Invoice all ${unbilled.length} ready`
                : 'Run billing'}
            </SubmitButton>
          </form>
        </div>
        <table className="periods">
          <thead>
            <tr>
              <th>Period</th>
              <th>Status</th>
              {METER_KEYS.map((key) => (
                <th key={key} className="amount">
                  {METERS[key].name}
                </th>
              ))}
              <th className="amount">Amount</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {[...periods].reverse().map((p) => (
              <tr key={p.index}>
                <td>
                  {formatDate(p.start)} – {formatDate(p.end)}
                </td>
                <td>
                  <span className={`status ${p.status}`}>
                    {STATUS_LABEL[p.status]}
                    {p.invoice && ` · ${p.invoice.number}`}
                  </span>
                </td>
                {METER_KEYS.map((key) => (
                  <td key={key} className="amount">
                    {number(p.quantities[key])}
                  </td>
                ))}
                <td className="amount">
                  {formatMoney(
                    p.invoice?.total ?? sum(buildLines(schedule, p.quantities)),
                  )}
                  {p.status === 'open' && (
                    <span className="muted small"> so far</span>
                  )}
                </td>
                <td className="amount">
                  {p.status === 'ready' && (
                    <form
                      action={invoicePeriod.bind(null, schedule.id, p.index)}
                    >
                      <SubmitButton className="secondary small">
                        Invoice
                      </SubmitButton>
                    </form>
                  )}
                  {p.status === 'open' && (
                    <span className="muted small">
                      Bills {formatDate(p.end)}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2>Invoices</h2>
            <p className="muted small">
              Quantities are frozen when the invoice is issued.
            </p>
          </div>
        </div>
        {invoices.length > 0 ? (
          <ul className="invoices">
            {[...invoices].reverse().map((invoice) => (
              <InvoiceRow key={invoice.id} invoice={invoice} />
            ))}
          </ul>
        ) : (
          <p className="muted small empty">No invoices yet.</p>
        )}
      </div>
    </section>
  )
}

function InvoiceRow({ invoice }: { invoice: Invoice }) {
  return (
    <li className="invoice">
      <div className="invoice-summary">
        <div>
          <strong>{invoice.number}</strong>
          <span className="muted small">
            {formatDate(invoice.periodStart)} – {formatDate(invoice.periodEnd)}
          </span>
        </div>
        <span className="badge">Issued</span>
        <strong className="amount">{formatMoney(invoice.total)}</strong>
      </div>
      <table className="lines">
        <tbody>
          {invoice.lines.map((line) => (
            <tr key={line.label}>
              <td>{line.label}</td>
              <td className="muted">
                {line.quantity !== null && line.unitAmount !== null
                  ? `${number(line.quantity)} × ${formatMoney(line.unitAmount, 4)}`
                  : ''}
              </td>
              <td className="amount">{formatMoney(line.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </li>
  )
}
