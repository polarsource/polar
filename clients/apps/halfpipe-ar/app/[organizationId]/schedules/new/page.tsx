import { workspace } from '../../../../lib/polar'
import { createSchedule } from '../../../actions'
import { Shell } from '../../../shell'
import { SubmitButton } from '../../../submit-button'

export const dynamic = 'force-dynamic'

const today = () => new Date().toISOString().slice(0, 10)

const firstOfMonthsAgo = (months: number) => {
  const now = new Date()
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - months, 1))
    .toISOString()
    .slice(0, 10)
}

export default async function NewSchedulePage({
  params,
}: {
  params: Promise<{ organizationId: string }>
}) {
  const { organizationId } = await params
  const org = await workspace(organizationId)
  const { meters } = await org.load()
  return (
    <Shell org={org}>
      <section className="stack">
        <div>
          <h1>New billing schedule</h1>
          <p className="muted">
            Halfpipe owns the contract and the invoices. Polar only gets a
            customer to attach usage to.
          </p>
        </div>
        <form
          action={createSchedule.bind(null, org.organization.key)}
          className="card form"
        >
          <label>
            Client
            <input name="clientName" defaultValue="Acme Robotics" required />
          </label>
          <label>
            Billing email
            <input
              name="clientEmail"
              type="email"
              defaultValue="ap@acme-robotics.test"
              required
            />
          </label>
          <label>
            Contract start
            <input
              name="startDate"
              type="date"
              defaultValue={firstOfMonthsAgo(2)}
              max={today()}
              required
            />
            <span className="hint">
              Bills monthly from this date. Pick a past date to have periods
              ready to invoice.
            </span>
          </label>
          <div className="row">
            <label>
              Platform fee / month
              <input
                name="baseFee"
                type="number"
                step="0.01"
                min="0"
                defaultValue="500"
              />
            </label>
            {meters.map((meter) => (
              <label key={meter.key}>
                {meter.name} / {meter.unit}
                <input
                  name={`rate_${meter.key}`}
                  type="number"
                  step="any"
                  min="0"
                  defaultValue={meter.rate / 100}
                  required
                />
              </label>
            ))}
          </div>
          <SubmitButton className="primary">Create schedule</SubmitButton>
        </form>
      </section>
    </Shell>
  )
}
