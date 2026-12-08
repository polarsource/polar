import LogoIcon from '@/components/Brand/logos/LogoIcon'
import { getOrganizationDisplayName, schemas } from '@polar-sh/client'
import { Avatar } from '@polar-sh/orbit'
import React from 'react'

interface Props {
  organization: schemas['Organization']
  fromMerchant: boolean
}

export const MessageAvatar = ({ organization, fromMerchant }: Props) => {
  if (fromMerchant) {
    return (
      <Avatar
        name={getOrganizationDisplayName(organization)}
        avatar_url={organization.avatar_url}
        className="h-7 w-7 text-[11px]"
      />
    )
  }

  return (
    <div className="dark:bg-polar-50 dark:text-polar-900 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gray-900 text-white">
      <LogoIcon className="h-5 w-5" />
    </div>
  )
}
