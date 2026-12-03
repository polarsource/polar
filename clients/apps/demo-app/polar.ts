import { RuntimeSDK } from '@polar-sh/polar'
import { createPolar, errors } from '@polar-sh/sdk/2027-01'
import { log } from './log'
import config from './polar.config'

const accessToken = process.env.POLAR_ACCESS_TOKEN

if (!accessToken) {
  throw new Error('POLAR_ACCESS_TOKEN is required in .env.local')
}

export const polar = RuntimeSDK(config, {
  accessToken,
  environment: 'sandbox',
  // baseUrl: 'http://127.0.0.1:8000',
})

// Requests accept only this config's keys where they take an external ID
const sdk = createPolar({
  accessToken,
  environment: 'sandbox',
  // baseUrl: 'http://127.0.0.1:8000',
  config,
})

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

const findProducts = async (recurring: boolean) => {
  const { items } = await sdk.products.list({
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

// Matches subscriptions on any version of the product
const findActiveSubscription = async (
  externalCustomerId: string,
  externalProductId?: 'free' | 'pro',
) => {
  const { items } = await sdk.subscriptions.list({
    external_customer_id: externalCustomerId,
    external_product_id: externalProductId,
    status: ['active', 'trialing'],
    limit: 1,
  })
  return items[0]
}

export const createProCheckout = async (externalId: string, origin: string) => {
  const subscription = await findActiveSubscription(externalId)

  const checkout = await sdk.checkouts.create({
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
  const { granted } = await polar
    .actor({ externalCustomerId: externalId })
    .access('custom_servers')
  return granted
}

export const ensureFreePlan = async (email: string, externalId: string) => {
  try {
    await sdk.customers.getExternal(externalId)
  } catch (error) {
    if (!(error instanceof errors.ResourceNotFound)) throw error
    log('Creating customer', externalId)
    await sdk.customers.create({ email, external_id: externalId })
  }

  if (await findActiveSubscription(externalId)) return

  log('Subscribing customer to the free plan', externalId)
  await sdk.subscriptions.create({
    external_product_id: 'free',
    external_customer_id: externalId,
  })

  // Credits are granted asynchronously after the subscription is created
  const customer = polar.actor({ externalCustomerId: externalId })
  const span = log.start('Waiting for free credits')
  const start = performance.now()
  while ((await customer.balance('tool_call')).balance === 0) {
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

  const actor = polar.actor({ externalCustomerId: externalId })
  const { balance } = await actor.balance('tool_call')

  log('Charging top-up off-session', topUp)
  const order = await sdk.orders.create({
    external_customer_id: externalId,
    external_product_id: topUp,
    currency: 'usd',
  })

  try {
    // Charges the payment method saved during the Pro checkout
    await sdk.orders.finalize(order.id, {})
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
  while ((await actor.balance('tool_call')).balance < target) {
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

  await polar
    .actor({ externalCustomerId: externalId })
    .grant('tool_call', SURVEY_CREDITS)
}

export const callTool = async (
  externalId: string,
  server: 'builtin' | 'custom',
  count: number,
) => {
  const customer = polar.actor({ externalCustomerId: externalId })
  let granted: boolean | undefined

  if (server === 'custom') {
    const benefitsSpan = log.start('Checking benefits')
    ;({ granted } = await customer.access('custom_servers'))
    benefitsSpan.end()

    if (!granted) {
      log('Customer has no custom servers benefit')
      return { paywall: true, granted }
    }
  }

  // Doesn't wait for a pristine balance, so it may not reflect the latest calls yet
  const { balance } = await customer.balance('tool_call')

  if (server === 'builtin' && balance < count) {
    log('Not enough balance, cannot do the thing')
    return { paywall: true, balance, granted }
  }

  // One event per call, so tracking keeps the balance's pristine state accurate
  const ingestSpan = log.start(`Ingesting ${count} tool_call`)
  await customer.track(
    Array.from({ length: count }, () => ({
      name: 'tool_call' as const,
      metadata: {
        tool: 'search',
        server,
        success: true,
        duration_ms: 420,
      },
    })),
  )
  ingestSpan.end()

  return { paywall: false, balance, granted }
}
