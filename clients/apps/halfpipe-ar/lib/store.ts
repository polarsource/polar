import { hash } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { DEFAULT_METERS, type Meter } from './meters'

// Everything Halfpipe owns lives here, not in Polar: the contract, the
// billing schedule, the prices and the invoices. Polar only stores usage.

export type Schedule = {
  id: string
  clientName: string
  clientEmail: string
  // Halfpipe's own ID for the client, used as the Polar external customer ID
  externalCustomerId: string
  startDate: string
  baseFee: number
  // Cents per unit, may be fractional. Meters added later bill at their
  // default rate.
  rates: Record<string, number>
  createdAt: string
}

export type InvoiceLine = {
  label: string
  quantity: number | null
  unitAmount: number | null
  amount: number
}

export type Invoice = {
  id: string
  number: string
  scheduleId: string
  periodStart: string
  periodEnd: string
  // Quantities as Polar reported them when the invoice was issued
  quantities: Record<string, number>
  lines: InvoiceLine[]
  total: number
  issuedAt: string
}

export type ApiCall = {
  at: string
  method: string
  path: string
  detail: string
  ok: boolean
  curl?: string
}

type State = {
  meters: Meter[]
  schedules: Schedule[]
  invoices: Invoice[]
  apiLog: ApiCall[]
}

const empty = (): State => ({
  meters: [...DEFAULT_METERS],
  schedules: [],
  invoices: [],
  apiLog: [],
})

// Parallel Polar calls each append to the log.
let queue: Promise<unknown> = Promise.resolve()

export function store(baseUrl: string, platformId: string, externalId: string) {
  const key = hash('sha256', JSON.stringify([baseUrl, platformId, externalId]))
  const file = path.join(process.cwd(), '.data', key + '.json')
  const load = async (): Promise<State> => {
    try {
      return { ...empty(), ...JSON.parse(await readFile(file, 'utf8')) }
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error
      return empty()
    }
  }

  const update = <T>(fn: (state: State) => T): Promise<T> => {
    const run = queue.then(async () => {
      const state = await load()
      const result = fn(state)
      await mkdir(path.dirname(file), { recursive: true })
      await writeFile(file, JSON.stringify(state, null, 2))
      return result
    })
    queue = run.catch(() => {})
    return run
  }

  const reset = () => update((state) => Object.assign(state, empty()))

  const getSchedule = async (id: string) => {
    const schedule = (await load()).schedules.find((s) => s.id === id)
    if (!schedule) throw new Error(`Unknown schedule ${id}`)
    return schedule
  }

  return { load, update, reset, getSchedule }
}
