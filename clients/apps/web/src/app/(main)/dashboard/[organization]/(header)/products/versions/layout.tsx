import { hasCatalogVersioning } from '@/utils/catalog'
import { MasterDetailLayout } from '@/components/Layout/MasterDetailLayout'
import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { notFound } from 'next/navigation'
import { PropsWithChildren, ReactNode } from 'react'
import { VersionsListSidebar } from './VersionsListSidebar'

export default async function Layout(
  props: PropsWithChildren<{
    params: Promise<{ organization: string }>
    // The open version's details, beside its page.
    properties: ReactNode
  }>,
) {
  const params = await props.params
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )
  if (!hasCatalogVersioning(organization)) {
    notFound()
  }

  return (
    <MasterDetailLayout
      listView={<VersionsListSidebar organization={organization} />}
      detailView={props.properties}
    >
      {props.children}
    </MasterDetailLayout>
  )
}
