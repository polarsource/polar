import { notFound } from 'next/navigation'
import {
  appliedCredits,
  buildLines,
  formatDate,
  formatMoney,
  periods as schedulePeriods,
  rateFor,
  sum,
} from '../../../../lib/billing'
import type { Meter } from '../../../../lib/meters'
import { workspace, type Workspace } from '../../../../lib/polar'
import { type Invoice, type Schedule } from '../../../../lib/store'
import { grantCredits, invoicePeriod, runBilling } from '../../../actions'
import { backfillUsage, sendLiveUsage } from '../../../usage-actions'
import { Shell } from '../../../shell'
import { Counter } from '../../../counter'
import { SubmitButton } from '../../../submit-button'
import { UsageLoop } from '../../../usage-loop'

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
  params: Promise<{ id: string; organizationId: string }>
}) {
  const { id, organizationId } = await params
  const org = await workspace(organizationId)
  const { schedules, invoices, meters } = await org.load()
  const schedule = schedules.find((s) => s.id === id)
  if (!schedule) notFound()

  return (
    <Shell org={org} activeId={schedule.id}>
      <ScheduleDetail
        org={org}
        schedule={schedule}
        meters={meters}
        invoices={invoices.filter((i) => i.scheduleId === schedule.id)}
      />
    </Shell>
  )
}

async function ScheduleDetail({
  org,
  schedule,
  meters,
  invoices,
}: {
  org: Workspace
  schedule: Schedule
  meters: Meter[]
  invoices: Invoice[]
}) {
  const organizationId = org.organization.id
  const now = new Date()
  const all = schedulePeriods(schedule, invoices, now)
  const period = all.at(-1)!

  // Every period so far. Invoiced periods use the lines frozen on the
  // invoice; the rest are read live from Polar.
  const periods = await Promise.all(
    all.map(async (p) => {
      const invoice = invoices.find(
        (i) => i.periodStart === p.start.toISOString(),
      )
      const end = p.end > now ? now : p.end
      const [quantities, credits] = invoice
        ? [invoice.quantities, null]
        : await Promise.all([
            org.getQuantities(schedule.externalCustomerId, p.start, end, {
              log: false,
            }),
            org.getCredits(schedule.externalCustomerId, p.start, end),
          ])
      const status: PeriodStatus = invoice
        ? 'invoiced'
        : p.end <= now
          ? 'ready'
          : 'open'
      const amount =
        invoice?.total ??
        sum(buildLines(schedule, meters, quantities, credits!))
      return { ...p, quantities, credits, amount, invoice, status }
    }),
  )
  const { quantities: current, credits: currentCredits } = periods.at(-1)!
  const credited = appliedCredits(meters, current, currentCredits!)
  const unbilled = periods.filter((p) => p.status === 'ready')
  // Unrounded, so a single API call ($0.0025) visibly moves the total.
  // Invoices still round each line to the cent.
  const projected =
    schedule.baseFee +
    meters.reduce(
      (total, meter) =>
        total +
        (current[meter.key] - credited[meter.key]) * rateFor(schedule, meter),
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
          {meters.map((meter) => (
            <div key={meter.key}>
              <dt>{meter.name}</dt>
              <dd>
                {formatMoney(rateFor(schedule, meter), 4)} / {meter.unit}
              </dd>
            </div>
          ))}
        </dl>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2>Credits</h2>
            <p className="muted small">
              Granted in Polar this period. They offset usage on this
              period&rsquo;s invoice and expire when it ends.
            </p>
          </div>
        </div>
        <div className="meters">
          {meters.map(({ key, name }) => (
            <div key={key} className="meter">
              <span className="muted small">{name} credits</span>
              <strong>{number(currentCredits![key])}</strong>
              <span className="muted small">
                {number(credited[key])} used ·{' '}
                {number(currentCredits![key] - credited[key])} left
              </span>
            </div>
          ))}
        </div>
        <form
          className="actions"
          action={grantCredits.bind(null, organizationId, schedule.id)}
        >
          <span className="muted small">Grant credits</span>
          <input
            name="units"
            type="number"
            min={1}
            step={1}
            defaultValue={100}
            required
            aria-label="Units"
          />
          <select name="meter" aria-label="Meter">
            {meters.map(({ key, name }) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
          <SubmitButton className="secondary small">Grant</SubmitButton>
        </form>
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
          {meters.map(({ key, name, unit, aggregation }) => (
            <div key={key} className="meter">
              <span className="muted small">{name}</span>
              <strong>
                <Counter
                  value={current[key]}
                  decimals={aggregation.func === 'count' ? 0 : 1}
                />
              </strong>
              <span className="muted small">{unit}</span>
            </div>
          ))}
        </div>
        <div className="actions">
          <span className="muted small">Simulate usage</span>
          <UsageLoop organizationId={organizationId} scheduleId={schedule.id} />
          {meters.map((meter) => (
            <form
              key={meter.key}
              action={sendLiveUsage.bind(
                null,
                organizationId,
                schedule.id,
                meter.key,
              )}
            >
              <SubmitButton className="secondary small">
                {meter.aggregation.func === 'count'
                  ? `+100 ${meter.event}`
                  : `+3 ${meter.event}`}
              </SubmitButton>
            </form>
          ))}
          <form action={backfillUsage.bind(null, organizationId, schedule.id)}>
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
          <form action={runBilling.bind(null, organizationId, schedule.id)}>
            <SubmitButton className="primary small">
              {unbilled.length > 0
                ? `Invoice ${unbilled.length} ready + current`
                : 'Run billing now'}
            </SubmitButton>
          </form>
        </div>
        <table className="periods">
          <thead>
            <tr>
              <th>Period</th>
              <th>Status</th>
              {meters.map(({ key, name }) => (
                <th key={key} className="amount">
                  {name}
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
                {meters.map(({ key }) => (
                  <td key={key} className="amount">
                    {key in p.quantities ? number(p.quantities[key]) : '—'}
                  </td>
                ))}
                <td className="amount">
                  {formatMoney(p.amount)}
                  {p.status === 'open' && (
                    <span className="muted small"> so far</span>
                  )}
                </td>
                <td className="amount">
                  {p.status === 'ready' && (
                    <form
                      action={invoicePeriod.bind(
                        null,
                        organizationId,
                        schedule.id,
                        p.index,
                      )}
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
