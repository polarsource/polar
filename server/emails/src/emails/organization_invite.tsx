import {
  Button,
  Footer,
  Intro,
  Text,
  WrapperPolar,
} from '../components/foundation'
import type { schemas } from '../types'

const ROLE_LABELS: Record<schemas['OrganizationRole'], string> = {
  owner: 'Owner',
  admin: 'Admin',
  finance: 'Finance',
  member: 'Member',
}

export function OrganizationInvite({
  email,
  organization_name,
  inviter_email,
  role,
  invite_url,
}: schemas['OrganizationInviteProps']) {
  return (
    <WrapperPolar
      preview={`You've been invited to ${organization_name} on Polar`}
    >
      <Intro>
        {inviter_email} has invited you to join{' '}
        <Text as="span" weight="bold">
          {organization_name}
        </Text>{' '}
        on Polar with the role &ldquo;{ROLE_LABELS[role]}&rdquo;.
      </Intro>
      <Text>
        Sign in with this email address to accept. The invitation expires in 7
        days.
      </Text>
      <Button href={invite_url}>Accept invitation</Button>
      <Footer email={email} />
    </WrapperPolar>
  )
}

OrganizationInvite.PreviewProps = {
  email: 'john@example.com',
  organization_id: '00000000-0000-0000-0000-000000000000',
  organization_name: 'Acme Inc.',
  inviter_email: 'admin@acme.com',
  role: 'finance',
  invite_url: 'https://polar.sh/invitations/polar_oi_example',
}

export default OrganizationInvite
