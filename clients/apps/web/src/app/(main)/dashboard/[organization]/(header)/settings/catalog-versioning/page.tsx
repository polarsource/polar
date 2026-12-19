import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { Metadata } from 'next'
import { notFound } from 'next/navigation'
import CatalogVersioningSetupPage from './CatalogVersioningSetupPage'

export async function generateMetadata(): Promise<Metadata> {
  return {
    title: 'Set up catalog versioning',
  }
}

export default async function Page(props: {
  params: Promise<{ organization: string }>
}) {
  const params = await props.params
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )
  const features = organization.feature_settings

  if (
    !features?.catalog_versioning_enabled ||
    features.config_as_code_enabled
  ) {
    notFound()
  }

  return <CatalogVersioningSetupPage organization={organization} />
}
