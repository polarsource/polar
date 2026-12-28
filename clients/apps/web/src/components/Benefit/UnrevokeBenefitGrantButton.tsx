import { toast } from '@/components/Toast/use-toast'
import { useUnrevokeBenefitGrant } from '@/hooks/queries/benefits'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { Button } from '@polar-sh/orbit'

export const useUnrevokeGrant = (grantId: string) => {
  const unrevoke = useUnrevokeBenefitGrant()

  const run = async () => {
    if (unrevoke.isPending) return
    const result = await unrevoke.mutateAsync(grantId).catch(() => null)
    if (!result) return

    if (result.error) {
      toast({
        title: 'Could not unrevoke benefit grant',
        description: extractApiErrorMessage(result.error),
      })
      return
    }
    toast({ title: 'Manual revocation cleared' })
  }

  return { run, isPending: unrevoke.isPending }
}

export const UnrevokeBenefitGrantButton = ({
  grantId,
}: {
  grantId: string
}) => {
  const { run, isPending } = useUnrevokeGrant(grantId)

  return (
    <Button size="sm" variant="ghost" loading={isPending} onClick={run}>
      Unrevoke
    </Button>
  )
}
