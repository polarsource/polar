import LandingLayout from '@/components/Landing/LandingLayout'
import { NotFound } from '@/components/Landing/NotFound'

export default async function MainNotFound() {
  return (
    <LandingLayout year={new Date().getFullYear()}>
      <NotFound />
    </LandingLayout>
  )
}
