import { createSchedule } from '../../actions'
import { Shell } from '../../shell'
import { SubmitButton } from '../../submit-button'

export const dynamic = 'force-dynamic'

const today = () => new Date().toISOString().slice(0, 10)

const firstOfMonthsAgo = (months: number) => {
  const now = new Date()
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - months, 1))
    .toISOString()
    .slice(0, 10)
}

export default function NewSchedulePage() {
  return (
    <Shell>
      <section className="stack">
        <div>
          <h1>New billing schedule</h1>
          <p className="muted">
            Halfpipe owns the contract and the invoices. Polar only gets a
            customer to attach usage to.
          </p>
        </div>
        <form action={createSchedule} className="card form">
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
            <label>
              Per 1,000 API calls
              <input
                name="apiCallsRate"
                type="number"
                step="0.01"
                min="0"
                defaultValue="2.50"
              />
            </label>
            <label>
              Per compute minute
              <input
                name="computeRate"
                type="number"
                step="0.01"
                min="0"
                defaultValue="0.12"
              />
            </label>
          </div>
          <SubmitButton className="primary">Create schedule</SubmitButton>
        </form>
      </section>
    </Shell>
  )
}
