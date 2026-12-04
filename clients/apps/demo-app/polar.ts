import { createPolar, errors } from '@polar-sh/sdk/2027-01'
import { log } from './log'
import config from './polar.config'

const accessToken = process.env.POLAR_ACCESS_TOKEN

if (!accessToken) {
  throw new Error('POLAR_ACCESS_TOKEN is required in .env.local')
}

// Requests accept only this config's keys where they take an external ID
export const polar = createPolar({
  accessToken,
  environment: 'sandbox',
  // baseUrl: 'http://127.0.0.1:8000',
  config,
})

// Latest tool_call ingested per customer. The server meters events
// asynchronously, so a customer meter modified before it isn't up to date yet.
const latestIngestedAt = new Map<string, Date>()

const markIngested = (externalId: string, timestamp: Date) => {
  const current = latestIngestedAt.get(externalId)
  if (current === undefined || timestamp > current) {
    latestIngestedAt.set(externalId, timestamp)
  }
}

export const getBalance = async (externalId: string) => {
  const { items } = await polar.customerMeters.list({
    external_customer_id: externalId,
    external_meter_id: 'tool_call',
    limit: 1,
  })
  const customerMeter = items[0]

  const ingestedAt = latestIngestedAt.get(externalId)
  const updatedAt = customerMeter
    ? new Date(customerMeter.modified_at ?? customerMeter.created_at)
    : undefined
  const pristine =
    ingestedAt === undefined ||
    (updatedAt !== undefined && updatedAt >= ingestedAt)
  if (pristine) latestIngestedAt.delete(externalId)

  return { balance: customerMeter?.balance ?? 0, pristine }
}

const hasBenefit = async (
  externalId: string,
  externalBenefitId: 'custom_servers',
) => {
  const { items } = await polar.benefitGrants.list({
    external_customer_id: externalId,
    external_benefit_id: externalBenefitId,
    is_granted: true,
    limit: 1,
  })
  return items.length > 0
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

const findProducts = async (recurring: boolean) => {
  const { items } = await polar.products.list({
    is_recurring: recurring,
    limit: 100,
  })
  return items
}

const findPlan = async (externalId: 'free' | 'pro') => {
  const plan = (await findProducts(true)).find(
    (product) => product.external_id === externalId,
  )
  if (!plan) {
    throw new Error(
      `The ${externalId} plan is not deployed in this environment.`,
    )
  }
  return plan
}

type Product = Awaited<ReturnType<typeof findPlan>>

const formatUsdPrice = (product: Product) => {
  const price = product.prices.find(
    (price) => price.amount_type === 'fixed' && price.price_currency === 'usd',
  )
  if (price?.amount_type !== 'fixed') {
    throw new Error(
      `The ${product.external_id} product has no fixed USD price.`,
    )
  }
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'usd',
    maximumFractionDigits: price.price_amount % 100 === 0 ? 0 : 2,
  }).format(price.price_amount / 100)
}

export const getProPrice = async () => formatUsdPrice(await findPlan('pro'))

const TOP_UPS = ['topup_100', 'topup_500', 'topup_1000'] as const

export type TopUp = (typeof TOP_UPS)[number]

const isTopUp = (externalId: string | null): externalId is TopUp =>
  TOP_UPS.includes(externalId as TopUp)

const creditedUnits = (product: Product) =>
  product.benefits.reduce(
    (units, benefit) =>
      benefit.type === 'meter_credit'
        ? units + benefit.properties.units
        : units,
    0,
  )

export const getTopUps = async () =>
  (await findProducts(false))
    .filter((product) => isTopUp(product.external_id))
    .sort((a, b) => creditedUnits(a) - creditedUnits(b))
    .map((product) => ({
      id: product.external_id as TopUp,
      units: creditedUnits(product),
      price: formatUsdPrice(product),
    }))

// The products polar.config.ts declares
type ExternalProductId = Extract<
  NonNullable<
    Parameters<typeof polar.subscriptions.list>[0]
  >['external_product_id'],
  string
>

// Matches subscriptions on any version of the product
const findActiveSubscription = async (
  externalCustomerId: string,
  externalProductId?: ExternalProductId,
) => {
  const { items } = await polar.subscriptions.list({
    external_customer_id: externalCustomerId,
    external_product_id: externalProductId,
    status: ['active', 'trialing'],
    limit: 1,
  })
  return items[0]
}

export const createProCheckout = async (externalId: string, origin: string) => {
  const subscription = await findActiveSubscription(externalId)

  const checkout = await polar.checkouts.create({
    external_products: ['pro'],
    external_customer_id: externalId,
    // Upgrades the free subscription instead of creating a second one
    subscription_id: subscription?.id,
    success_url: `${origin}/?checkout_id={CHECKOUT_ID}`,
    return_url: origin,
  })
  return checkout.url
}

export const isPro = async (externalId: string) => {
  if (!(await findActiveSubscription(externalId, 'pro'))) return false

  // Benefits are granted asynchronously after the subscription becomes active
  return hasBenefit(externalId, 'custom_servers')
}

export const ensureFreePlan = async (email: string, externalId: string) => {
  try {
    await polar.customers.getExternal(externalId)
  } catch (error) {
    if (!(error instanceof errors.ResourceNotFound)) throw error
    log('Creating customer', externalId)
    await polar.customers.create({ email, external_id: externalId })
  }

  if (await findActiveSubscription(externalId)) return

  log('Subscribing customer to the free plan', externalId)
  await polar.subscriptions.create({
    external_product_id: 'free',
    external_customer_id: externalId,
  })

  // Credits are granted asynchronously after the subscription is created
  const span = log.start('Waiting for free credits')
  const start = performance.now()
  while ((await getBalance(externalId)).balance === 0) {
    if (performance.now() - start > 10000) break
    await wait(500)
  }
  span.end()
}

export const purchaseTopUp = async (externalId: string, topUp: TopUp) => {
  // Server actions accept any input, so don't trust the client's pack
  if (!isTopUp(topUp)) throw new Error(`Unknown top-up ${String(topUp)}`)
  if (!(await isPro(externalId))) {
    return { error: 'Top-ups are only available on the Pro plan.' }
  }

  const topUpProduct = (await findProducts(false)).find(
    (product) => product.external_id === topUp,
  )
  if (!topUpProduct) {
    throw new Error(`The ${topUp} product is not deployed in this environment.`)
  }

  const { balance } = await getBalance(externalId)

  log('Charging top-up off-session', topUp)
  const order = await polar.orders.create({
    external_customer_id: externalId,
    external_product_id: topUp,
    currency: 'usd',
  })

  try {
    // Charges the payment method saved during the Pro checkout
    await polar.orders.finalize(order.id, {})
  } catch (error) {
    if (
      error instanceof errors.OrdersFinalize402Error ||
      error instanceof errors.OrdersFinalize403Error
    ) {
      log('Top-up charge failed', error.error.detail)
      return { error: error.error.detail }
    }
    throw error
  }

  // Credits are granted asynchronously after the order is paid
  const span = log.start('Waiting for top-up credits')
  const start = performance.now()
  const target = balance + creditedUnits(topUpProduct)
  while ((await getBalance(externalId)).balance < target) {
    if (performance.now() - start > 10000) break
    await wait(500)
  }
  span.end()

  return { error: undefined }
}

export const SURVEY_CREDITS = 10

export const grantSurveyCredits = async (
  externalId: string,
  answer: string,
) => {
  log(`Survey answer: ${answer}`)

  const event = await polar.customerMeters.credits({
    external_customer_id: externalId,
    external_meter_id: 'tool_call',
    units: SURVEY_CREDITS,
    rollover: false,
  })
  markIngested(externalId, new Date(event.timestamp))
}

export const callTool = async (
  externalId: string,
  server: 'builtin' | 'custom',
  count: number,
) => {
  let granted: boolean | undefined

  if (server === 'custom') {
    const benefitsSpan = log.start('Checking benefits')
    granted = await hasBenefit(externalId, 'custom_servers')
    benefitsSpan.end()

    if (!granted) {
      log('Customer has no custom servers benefit')
      return { paywall: true, granted }
    }
  }

  // Doesn't wait for a pristine balance, so it may not reflect the latest calls yet
  const { balance } = await getBalance(externalId)

  if (server === 'builtin' && balance < count) {
    log('Not enough balance, cannot do the thing')
    return { paywall: true, balance, granted }
  }

  const ingestSpan = log.start(`Ingesting ${count} tool_call`)
  const timestamp = new Date()
  const { inserted } = await polar.events.ingest({
    events: Array.from({ length: count }, () => ({
      external_customer_id: externalId,
      name: 'tool_call',
      timestamp: timestamp.toISOString(),
      metadata: {
        tool: 'search',
        server,
        success: true,
        duration_ms: 420,
      },
    })),
  })
  if (inserted > 0) markIngested(externalId, timestamp)
  ingestSpan.end()

  return { paywall: false, balance, granted }
}
