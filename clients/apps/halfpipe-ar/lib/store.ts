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

const FILE = path.join(process.cwd(), '.data', 'halfpipe.json')

const empty = (): State => ({
  meters: [...DEFAULT_METERS],
  schedules: [],
  invoices: [],
  apiLog: [],
})

export const load = async (): Promise<State> => {
  try {
    return { ...empty(), ...JSON.parse(await readFile(FILE, 'utf8')) }
  } catch {
    return empty()
  }
}

// Read-modify-write on a JSON file is fine for a single-user demo, as long as
// writes run one at a time: parallel Polar calls each log an entry
let queue: Promise<unknown> = Promise.resolve()

export const update = <T>(fn: (state: State) => T): Promise<T> => {
  const run = queue.then(async () => {
    const state = await load()
    const result = fn(state)
    await mkdir(path.dirname(FILE), { recursive: true })
    await writeFile(FILE, JSON.stringify(state, null, 2))
    return result
  })
  queue = run.catch(() => {})
  return run
}

export const reset = () => update((state) => Object.assign(state, empty()))
