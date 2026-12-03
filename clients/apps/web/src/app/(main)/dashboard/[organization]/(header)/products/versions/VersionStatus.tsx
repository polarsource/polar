import {
  StatusLabel,
  type StatusIconProps,
} from '@/components/Shared/StatusIcon'
import { schemas } from '@polar-sh/client'

type Status = schemas['Catalog']['status']

const VersionStatusDisplayTitle: Record<Status, string> = {
  draft: 'Draft',
  live: 'Current',
  archived: 'Archived',
}

const VersionStatusDescription: Record<Status, string> = {
  draft: 'Saved, but not published. Nothing changes for customers until it is.',
  live: 'The published version. New checkouts sell what is in it.',
  archived:
    'Replaced by a later version. Customers who bought from it keep what they bought.',
}

const VersionStatusIcon: Record<Status, StatusIconProps> = {
  draft: { shape: 'dashed' },
  live: { shape: 'check', tone: 'green' },
  archived: { shape: 'check' },
}

export const VersionStatus = ({ status }: { status: Status }) => (
  <StatusLabel
    {...VersionStatusIcon[status]}
    label={VersionStatusDisplayTitle[status]}
    description={VersionStatusDescription[status]}
  />
)
