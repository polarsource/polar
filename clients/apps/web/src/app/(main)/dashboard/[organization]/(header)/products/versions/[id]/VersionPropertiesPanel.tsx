'use client'

import { schemas } from '@polar-sh/client'
import { useVersionProperties, VersionProperties } from './VersionProperties'

// The version's details as a surface of their own, beside the main card on
// wide screens. Narrower ones show them inside the page instead.
export const VersionPropertiesPanel = ({
  organization,
  catalogId,
}: {
  organization: schemas['Organization']
  catalogId: string
}) => {
  const properties = useVersionProperties(organization, catalogId)
  if (!properties) return null
  return (
    <aside className="dark:bg-polar-900 dark:border-polar-800 hidden w-[296px] shrink-0 flex-col overflow-y-auto rounded-2xl border border-gray-200 bg-white shadow-xs 2xl:flex">
      <VersionProperties organization={organization} {...properties} />
    </aside>
  )
}
