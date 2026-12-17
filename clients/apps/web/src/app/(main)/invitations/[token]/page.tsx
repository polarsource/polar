import { getLoginPath } from '@/utils/login'
import { getAuthenticatedUser } from '@/utils/user'
import { Button } from '@polar-sh/orbit'
import { Metadata } from 'next'
import Link from 'next/link'
import AcceptInvitation from './AcceptInvitation'
import { InvitationShell } from './InvitationShell'

export const metadata: Metadata = {
  title: 'Organization invitation',
}

export default async function Page(props: {
  params: Promise<{ token: string }>
}) {
  const { token } = await props.params
  const user = await getAuthenticatedUser()

  if (!user) {
    return (
      <InvitationShell
        title="Log in to accept your invitation"
        description="Log in with the email address the invitation was sent to. You'll come back here to accept it."
      >
        <Link href={getLoginPath(`/invitations/${token}`)}>
          <Button size="lg">Log in</Button>
        </Link>
      </InvitationShell>
    )
  }

  return <AcceptInvitation token={token} email={user.email} />
}
