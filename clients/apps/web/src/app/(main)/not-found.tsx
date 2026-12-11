import LandingLayout from '@/components/Landing/LandingLayout'
import { NotFound } from '@/components/Landing/NotFound'

export default function MainNotFound() {
  // oxlint-disable-next-line react/purity -- server component: renders once per request, never re-renders on the client
  const year = new Date().getFullYear()
  return (
    <LandingLayout year={year}>
      <NotFound />
    </LandingLayout>
  )
}
