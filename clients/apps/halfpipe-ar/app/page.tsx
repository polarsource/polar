import { redirect } from 'next/navigation'
import { load } from '../lib/store'

export const dynamic = 'force-dynamic'

export default async function Page() {
  const [first] = (await load()).schedules
  redirect(first ? `/schedules/${first.id}` : '/schedules/new')
}
