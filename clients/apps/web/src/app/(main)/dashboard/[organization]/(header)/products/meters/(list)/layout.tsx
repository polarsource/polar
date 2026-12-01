import { MasterDetailLayout } from '@/components/Layout/MasterDetailLayout'
import { MeterListSidebar } from '@/components/Meter/MeterListSidebar'
import { getOrganizationBySlugOrNotFound } from '@/utils/organization'
import { PropsWithChildren, ReactNode } from 'react'

export default async function Layout(
  props: PropsWithChildren<{
    params: Promise<{ organization: string }>
    // The selected meter's properties, beside its page.
    properties: ReactNode
  }>,
) {
  const params = await props.params
  const organization = await getOrganizationBySlugOrNotFound(
    params.organization,
  )

  return (
    <MasterDetailLayout
      flush
      listView={<MeterListSidebar organization={organization} />}
      detailView={props.properties}
    >
      {props.children}
    </MasterDetailLayout>
  )
}
