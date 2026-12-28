'use client'

import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { RemovedTab } from '../RemovedTab'
import { VersionsPageFrame } from '../VersionsPageFrame'

export const RemovedPage = ({
  organization,
}: {
  organization: schemas['Organization']
}) => (
  <VersionsPageFrame
    organization={organization}
    title={
      <Text variant="heading-xxs" as="h1">
        Removed
      </Text>
    }
  >
    <RemovedTab organization={organization} />
  </VersionsPageFrame>
)
