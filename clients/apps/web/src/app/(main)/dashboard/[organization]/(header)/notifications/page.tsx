import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { Metadata } from 'next'
import NotificationsPage from './NotificationsPage'

export async function generateMetadata(): Promise<Metadata> {
  return {
    title: 'Notifications',
  }
}

export default async function Page(props: {
  params: Promise<{ organization: string }>
}) {
  const params = await props.params
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )

  return <NotificationsPage organization={organization} />
}
