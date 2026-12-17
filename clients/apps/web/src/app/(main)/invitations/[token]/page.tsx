import Auth from '@/components/Auth/Auth'
import {
  checkAuthenticationSession,
  getAuthenticationSessionRedirectPath,
  type LoginMethod,
} from '@/utils/auth'
import { getServerSideAPI } from '@/utils/client/serverside'
import { getAuthenticatedUser } from '@/utils/user'
import { Metadata } from 'next'
import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import AcceptInvitation from './AcceptInvitation'
import { InvitationShell, invitationSummary } from './InvitationShell'
import { SignOutButton } from './SignOutButton'

export const metadata: Metadata = {
  title: 'Organization invitation',
}

export default async function Page(props: {
  params: Promise<{ token: string }>
}) {
  const { token } = await props.params
  const api = await getServerSideAPI()
  const { data: invitation, response } = await api.GET(
    '/v1/organization-invitations/{token}',
    { params: { path: { token } }, cache: 'no-store' },
  )

  if (!invitation) {
    if (response.status !== 404) {
      throw new Error(`Unexpected invitation status ${response.status}`)
    }
    return (
      <InvitationShell
        title="This invitation isn't valid"
        description="It may have expired, been revoked, or already been used. Ask an admin of the organization to invite you again."
      />
    )
  }

  const user = await getAuthenticatedUser()

  if (!user) {
    const authenticationSession = await checkAuthenticationSession(api)
    const redirectPath = getAuthenticationSessionRedirectPath(
      authenticationSession,
    )
    if (redirectPath) {
      redirect(redirectPath)
    }
    const lastLoginMethod =
      (await cookies()).get('polar_last_login_method')?.value ?? null

    return (
      <InvitationShell
        title={`Join ${invitation.organization_name}`}
        description={`${invitationSummary(invitation)} Sign in with ${invitation.email} to accept.`}
      >
        <Auth
          authenticationSession={authenticationSession}
          lastLoginMethod={lastLoginMethod as LoginMethod | null}
          returnTo={`/invitations/${token}`}
          email={invitation.email}
        />
      </InvitationShell>
    )
  }

  if (user.email.toLowerCase() !== invitation.email) {
    return (
      <InvitationShell
        title={`This invitation was sent to ${invitation.email}`}
        description={`You're signed in as ${user.email}. Sign out, then sign in with ${invitation.email} to accept it.`}
      >
        <SignOutButton returnTo={`/invitations/${token}`} />
      </InvitationShell>
    )
  }

  return <AcceptInvitation token={token} invitation={invitation} />
}
