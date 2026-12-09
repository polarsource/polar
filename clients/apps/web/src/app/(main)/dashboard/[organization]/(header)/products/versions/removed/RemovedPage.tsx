'use client'

import { schemas } from '@polar-sh/client'
import { Heading } from '@polar-sh/orbit'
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
      <Heading level={1} size="xxs">
        Removed
      </Heading>
    }
  >
    <RemovedTab organization={organization} />
  </VersionsPageFrame>
)
