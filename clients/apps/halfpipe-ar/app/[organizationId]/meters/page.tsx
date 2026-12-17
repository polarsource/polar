import { formatMoney } from '../../../lib/billing'
import {
  AGGREGATIONS,
  describeMeter,
  meterExternalId,
} from '../../../lib/meters'
import { workspace } from '../../../lib/polar'
import { createMeter } from '../../actions'
import { Shell } from '../../shell'
import { SubmitButton } from '../../submit-button'

export const dynamic = 'force-dynamic'

export default async function MetersPage({
  params,
}: {
  params: Promise<{ organizationId: string }>
}) {
  const { organizationId } = await params
  const org = await workspace(organizationId)
  const { meters } = await org.load()

  return (
    <Shell org={org} section="meters">
      <section className="stack">
        <div>
          <h1>Meters</h1>
          <p className="muted">
            What {org.organization.name} bills its clients for. Halfpipe creates
            a matching meter in Polar, which counts the events; prices stay in
            Halfpipe.
          </p>
        </div>

        <div className="card">
          <table className="periods">
            <thead>
              <tr>
                <th>Meter</th>
                <th>Counts</th>
                <th>Polar meter</th>
                <th className="amount">Default price</th>
              </tr>
            </thead>
            <tbody>
              {meters.map((meter) => (
                <tr key={meter.key}>
                  <td>{meter.name}</td>
                  <td className="muted">{describeMeter(meter)}</td>
                  <td>
                    <code>{meterExternalId(meter.key)}</code>
                  </td>
                  <td className="amount">
                    {formatMoney(meter.rate, 4)} / {meter.unit}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <form
          action={createMeter.bind(null, org.organization.key)}
          className="card form"
        >
          <h2>New meter</h2>
          <div className="row">
            <label>
              Name
              <input name="name" placeholder="Storage" required />
            </label>
            <label>
              Event name
              <input name="event" placeholder="storage_used" required />
              <span className="hint">The event your product sends.</span>
            </label>
            <label>
              Unit
              <input name="unit" placeholder="GB" required />
            </label>
          </div>
          <div className="row">
            <label>
              Aggregation
              <select name="func" defaultValue="sum">
                {AGGREGATIONS.map((func) => (
                  <option key={func} value={func}>
                    {func}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Property
              <input name="property" placeholder="gb" />
              <span className="hint">
                Metadata field to aggregate. Not used for count.
              </span>
            </label>
            <label>
              Default price / unit
              <input
                name="rate"
                type="number"
                step="any"
                min="0"
                defaultValue="0.10"
                required
              />
              <span className="hint">New schedules start from this.</span>
            </label>
          </div>
          <SubmitButton className="primary">Create meter</SubmitButton>
        </form>
      </section>
    </Shell>
  )
}
