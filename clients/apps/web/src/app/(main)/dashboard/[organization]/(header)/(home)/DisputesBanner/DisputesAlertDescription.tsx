import { DisputeResponseDeadline } from '@/utils/dispute'
import { schemas } from '@polar-sh/client'
import { DisputeResponseInstructions } from './DisputeResponseInstructions'
import { DisputeSummary } from './DisputeSummary'

interface Props {
  dispute: schemas['Dispute'] | undefined
  deadline: DisputeResponseDeadline
}

export const DisputesAlertDescription = ({ dispute, deadline }: Props) =>
  dispute ? (
    <>
      <DisputeSummary dispute={dispute} />{' '}
      <DisputeResponseInstructions deadline={deadline} subject="the dispute" />
    </>
  ) : (
    <>
      Customers disputed payments.{' '}
      <DisputeResponseInstructions
        deadline={deadline}
        subject="the first dispute"
      />
    </>
  )
