import {
  BILLING_PLATFORM_OPTIONS,
  QUALIFYING_VOLUMES,
} from '@/components/Landing/contact/salesOptions'
import { addToList, createPerson, upsertCompany } from '@/utils/attio'
import * as Sentry from '@sentry/nextjs'
import { NextResponse } from 'next/server'
import { z } from 'zod'

const FREE_EMAIL_DOMAINS = new Set([
  'gmail.com',
  'googlemail.com',
  'outlook.com',
  'hotmail.com',
  'live.com',
  'yahoo.com',
  'icloud.com',
  'me.com',
  'proton.me',
  'protonmail.com',
  'aol.com',
  'gmx.com',
  'mail.com',
  'qq.com',
  '163.com',
])

const requestSchema = z.object({
  firstName: z.string().min(1).max(100),
  lastName: z.string().min(1).max(100),
  email: z.email().max(200),
  company: z.string().min(1).max(200),
  website: z.string().min(1).max(500),
  monthlyVolume: z.enum(QUALIFYING_VOLUMES),
  currentBillingPlatform: z
    .enum(BILLING_PLATFORM_OPTIONS)
    .or(z.literal(''))
    .optional()
    .default(''),
  polarOrgSlug: z.string().max(200).optional().default(''),
  message: z.string().min(1).max(2000),
})

type SalesRequest = z.infer<typeof requestSchema>

const isWorkEmail = (email: string) => {
  const domain = email.split('@').pop()?.toLowerCase() ?? ''
  return !FREE_EMAIL_DOMAINS.has(domain)
}

// Select attribute option titles must match the choices configured on the
// Attio list (mirrors MONTHLY_VOLUME_OPTIONS / BILLING_PLATFORM_OPTIONS).
const buildEntryValues = (
  data: SalesRequest,
  personRecordId: string,
): Record<string, unknown> => ({
  monthly_volume: [{ option: data.monthlyVolume }],
  ...(data.currentBillingPlatform && {
    current_billing_platform: [{ option: data.currentBillingPlatform }],
  }),
  ...(data.polarOrgSlug && { polar_org_slug: data.polarOrgSlug }),
  message: data.message,
  work_email: isWorkEmail(data.email),
  contact: [{ target_object: 'people', target_record_id: personRecordId }],
})

const misconfigured = (variable: string) => {
  console.error(`[contact-sales] ${variable} is not configured.`)
  Sentry.captureMessage(`contact-sales: ${variable} missing`, 'error')
  return NextResponse.json(
    { error: 'Submission service is not configured' },
    { status: 500 },
  )
}

export async function POST(req: Request) {
  let body: unknown
  try {
    body = await req.json()
  } catch {
    return NextResponse.json({ error: 'Invalid JSON' }, { status: 400 })
  }

  const parsed = requestSchema.safeParse(body)
  if (!parsed.success) {
    return NextResponse.json(
      { error: 'Invalid request', issues: parsed.error.issues },
      { status: 400 },
    )
  }
  const data = parsed.data

  if (!process.env.ATTIO_API_KEY) {
    return misconfigured('ATTIO_API_KEY')
  }
  const listId = process.env.ATTIO_SALES_LIST_ID
  if (!listId) {
    return misconfigured('ATTIO_SALES_LIST_ID')
  }

  try {
    const company = await upsertCompany({
      name: data.company,
      website: data.website,
    })
    const person = await createPerson({
      firstName: data.firstName,
      lastName: data.lastName,
      email: data.email,
      companyRecordId: company.id.record_id,
    })
    await addToList({
      listId,
      parentRecordId: company.id.record_id,
      parentObject: 'companies',
      entryValues: buildEntryValues(data, person.id.record_id),
    })
    return NextResponse.json({ ok: true })
  } catch (error) {
    console.error('[contact-sales] Attio forward failed:', error)
    Sentry.captureException(error)
    return NextResponse.json(
      { error: 'Failed to submit request' },
      { status: 502 },
    )
  }
}
