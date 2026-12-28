import ImpersonationBanner from '@/components/Impersonation/ImpersonationBanner'
import DashboardLayout from '@/components/Layout/DashboardLayout'
import { ONBOARDING_LAUNCHED_COOKIE } from '@/utils/cookies'
import { SidebarProvider } from '@polar-sh/ui/components/ui/sidebar'
import { cookies } from 'next/headers'

export default async function Layout({
  children,
}: {
  children: React.ReactNode
}) {
  const arriving = (await cookies()).has(ONBOARDING_LAUNCHED_COOKIE)
  return (
    <>
      <ImpersonationBanner />
      <SidebarProvider open>
        <DashboardLayout arriving={arriving}>{children}</DashboardLayout>
      </SidebarProvider>
    </>
  )
}
