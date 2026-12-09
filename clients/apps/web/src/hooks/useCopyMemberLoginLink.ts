import { getCustomerPortalPath } from '@/utils/customerPortalPath'
import { toast } from '@/components/Toast/use-toast'
import { CONFIG } from '@/utils/config'
import { useCallback } from 'react'
import { useSafeCopy } from './clipboard'

export const useCopyMemberLoginLink = (organizationSlug: string | null) => {
  const safeCopy = useSafeCopy(toast)

  return useCallback(
    async (memberEmail: string) => {
      if (!organizationSlug) return

      const link = `${CONFIG.FRONTEND_BASE_URL}${getCustomerPortalPath(organizationSlug)}/request?email=${encodeURIComponent(
        memberEmail,
      )}`
      await safeCopy(link)
      toast({
        title: 'Login link copied',
        description:
          'Share it with the member to sign in to the customer portal.',
      })
    },
    [organizationSlug, safeCopy],
  )
}
