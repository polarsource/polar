import revalidate from '@/app/actions'
import { toast } from '@/components/Toast/use-toast'
import { invalidatePaidOrder } from '@/hooks/queries/customerPortal'
import { isReactivationOrder } from '@/utils/order'
import { type schemas } from '@polar-sh/client'
import { useRouter } from 'next/navigation'

export const useHandleOrderPaid = (
  order: schemas['CustomerOrder'],
  doneHref: string,
) => {
  const router = useRouter()

  return async () => {
    invalidatePaidOrder()
    // The order is paid either way, so a failed revalidation mustn't block the redirect
    await revalidate('customer_portal').catch(() => {})
    toast(
      isReactivationOrder(order)
        ? {
            title: 'Subscription reactivated',
            description: 'Your subscription is active again.',
          }
        : {
            title: 'Payment successful',
            description: 'Your order has been paid.',
          },
    )
    router.push(doneHref)
  }
}
