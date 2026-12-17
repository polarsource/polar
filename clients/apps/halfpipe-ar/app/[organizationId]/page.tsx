import { redirect } from 'next/navigation'
import { workspace } from '../../lib/polar'

export const dynamic = 'force-dynamic'

export default async function Page({
  params,
}: {
  params: Promise<{ organizationId: string }>
}) {
  const { organizationId } = await params
  const org = await workspace(organizationId)
  const [first] = (await org.load()).schedules
  redirect(`/${org.organization.key}/schedules/${first?.id ?? 'new'}`)
}
