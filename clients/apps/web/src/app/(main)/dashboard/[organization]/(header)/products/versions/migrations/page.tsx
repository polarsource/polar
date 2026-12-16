import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { Metadata } from 'next'
import { MigrationsPage } from './MigrationsPage'

export async function generateMetadata(): Promise<Metadata> {
  return {
    title: 'Migrations', // " | Polar is added by the template"
  }
}

export default async function Page(props: {
  params: Promise<{ organization: string }>
  searchParams: Promise<{ migration?: string }>
}) {
  const params = await props.params
  const { migration } = await props.searchParams
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )

  return (
    <MigrationsPage organization={organization} linkedMigrationId={migration} />
  )
}
