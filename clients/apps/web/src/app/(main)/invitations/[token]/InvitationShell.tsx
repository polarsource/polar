import { PolarLogotype } from '@/components/Layout/Public/PolarLogotype'
import { schemas } from '@polar-sh/client'
import { ReactNode } from 'react'

export const invitationSummary = (
  invitation: schemas['OrganizationInvitationPreview'],
) =>
  invitation.inviter_email
    ? `${invitation.inviter_email} invited you to join ${invitation.organization_name} on Polar.`
    : `You're invited to join ${invitation.organization_name} on Polar.`

export const InvitationShell = ({
  title,
  description,
  children,
}: {
  title: string
  description: ReactNode
  children?: ReactNode
}) => (
  <div className="flex h-screen w-full grow items-center justify-center">
    <div className="dark:bg-polar-900 flex w-full max-w-md flex-col justify-between gap-8 rounded-3xl bg-gray-50 p-12 wrap-anywhere">
      <div className="flex flex-col gap-y-4">
        <PolarLogotype logoVariant="icon" size={48} />
        <div className="flex flex-col gap-4">
          <h2 className="text-2xl text-black dark:text-white">{title}</h2>
          <span className="dark:text-polar-400 text-lg text-balance text-gray-500">
            {description}
          </span>
        </div>
      </div>
      {children}
    </div>
  </div>
)
