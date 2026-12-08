import { isDashboardOrganization } from '@/utils/organizationIdentity'
import { SupportButton } from '@/components/Feedback/SupportButton'
import { useHasPermission } from '@/hooks/permissions'
import { useAuth, useLogout } from '@/hooks/auth'
import { NotificationsPopover } from '@/components/Notifications/NotificationsPopover'
import { OmniSearch } from '@/components/Search/OmniSearch'
import { CONFIG } from '@/utils/config'
import { isImpersonating } from '@/utils/impersonation'
import {
  ArrowOutwardOutlined,
  KeyboardArrowDown,
  LockOutlined,
  Search,
} from '@polar-sh/orbit/icons'
import { getOrganizationDisplayName, schemas } from '@polar-sh/client'
import { Avatar, Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from '@polar-sh/ui/components/atoms/Sidebar'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@polar-sh/ui/components/ui/dropdown-menu'
import { Separator } from '@polar-sh/ui/components/ui/separator'
import * as m from 'motion/react-m'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { PolarLogotype } from '../Public/PolarLogotype'
import {
  AccountNavigation,
  OrganizationNavigation,
  SettingsNavigationHeader,
  useIsSettingsPath,
} from './DashboardNavigation'
import { useOrganizationSubscription } from '@/hooks/queries'

export const DashboardSidebar = ({
  type = 'organization',
  organization,
}: {
  type?: 'organization' | 'account'
  organization?: schemas['Organization']
}) => {
  const router = useRouter()
  const { currentUser, userOrganizations } = useAuth()
  const organizations = userOrganizations.filter(isDashboardOrganization)
  const memberOrganizations = currentUser?.member_organizations ?? []
  const logout = useLogout()

  const [searchOpen, setSearchOpen] = useState(false)
  const isSettingsPath = useIsSettingsPath(organization)
  const isSubSidebar = type === 'account' || isSettingsPath

  const canManageBilling = useHasPermission(
    organization?.id,
    'organization:manage',
  )
  const subscriptionPlan = useOrganizationSubscription(
    organization?.id,
    canManageBilling,
  )
  const isOnFreePlan = subscriptionPlan.data?.subscription_id === null

  const navigateToOrganization = (org: schemas['Organization']) => {
    router.push(`/dashboard/${org.slug}`)
  }

  const accessibleOrganizationIds = new Set(organizations.map((org) => org.id))
  const signInOrganizations = memberOrganizations.filter(
    (org) =>
      isDashboardOrganization(org) && !accessibleOrganizationIds.has(org.id),
  )
  const signInToOrganization = (org: schemas['MemberOrganization']) => {
    if (org.requires_sso) {
      router.push(`/auth/sso/${org.slug}`)
      return
    }
    const searchParams = new URLSearchParams({
      sso_discovery: 'false',
      return_to: `/dashboard/${org.slug}`,
    })
    router.push(`/auth?${searchParams.toString()}`)
  }

  const [_isImpersonating, setIsImpersonating] = useState(false)
  useEffect(() => {
    // oxlint-disable-next-line react-hooks/set-state-in-effect -- client-only cookie read to avoid hydration mismatch
    setIsImpersonating(isImpersonating())
  }, [])
  const isTopBannerVisible = CONFIG.IS_SANDBOX || _isImpersonating

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        setSearchOpen(true)
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [])

  return (
    <Sidebar variant="inset" collapsible="icon">
      <SidebarHeader
        className={twMerge(
          'flex flex-row items-center justify-between md:pt-3.5',
          isTopBannerVisible && 'md:pt-10',
        )}
      >
        <div className="ml-1">
          <PolarLogotype
            size={24}
            href={
              organization ? `/dashboard/${organization.slug}` : '/dashboard'
            }
          />
        </div>
        <m.div
          className="flex flex-row items-center gap-2"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 1 }}
        >
          <NotificationsPopover />
          <Button
            className="relative size-8! p-0"
            variant="ghost"
            onClick={() => setSearchOpen(true)}
            aria-label="Search"
          >
            <Search size={16} aria-hidden="true" />
          </Button>
        </m.div>
      </SidebarHeader>

      {type === 'organization' && organization && isSettingsPath && (
        <div className="px-2 pt-2">
          <SettingsNavigationHeader organization={organization} />
        </div>
      )}

      <SidebarContent className="gap-4 px-2 py-2">
        {type === 'organization' && organization && (
          <OmniSearch
            open={searchOpen}
            onOpenChange={setSearchOpen}
            organization={organization}
          />
        )}
        <m.div
          className="flex flex-col items-center gap-2"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 1 }}
        >
          {type === 'account' && <AccountNavigation />}
          {type === 'organization' && organization && (
            <OrganizationNavigation organization={organization} />
          )}
        </m.div>
      </SidebarContent>
      <SidebarFooter>
        {isOnFreePlan && !isSubSidebar && (
          <div className="dark:bg-polar-900 dark:border-polar-700 flex flex-col gap-y-2 rounded-sm border border-gray-100 bg-white p-4">
            <h3 className="text-sm">Introducing Polar Plans</h3>
            <p className="dark:text-polar-500 text-sm text-gray-500">
              Get a lower fee with our subscription plans
            </p>
            <Link
              className="text-sm text-indigo-500"
              href={`/dashboard/${organization?.slug}/settings/billing/change-plan`}
            >
              Upgrade
            </Link>
          </div>
        )}

        {!isSubSidebar && (
          <>
            {type === 'organization' && organization && (
              <SupportButton organization={organization} />
            )}
            <a
              className={twMerge(
                'flex flex-row items-center rounded-lg border border-transparent text-sm transition-colors dark:border-transparent',
                'dark:text-polar-500 dark:hover:text-polar-200 text-gray-500 hover:text-black',
              )}
              href="https://polar.sh/docs"
              target="_blank"
              rel="noopener noreferrer"
            >
              <ArrowOutwardOutlined className="ml-2" fontSize="inherit" />
              <span className="ml-4 font-medium">Documentation</span>
            </a>
            <Separator />
          </>
        )}
        {type === 'organization' && organization && (
          <SidebarMenu>
            <SidebarMenuItem>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <SidebarMenuButton>
                    <Avatar
                      name={getOrganizationDisplayName(organization)}
                      avatar_url={organization.avatar_url}
                      className="h-6 w-6"
                    />
                    <span className="min-w-0 truncate">
                      {getOrganizationDisplayName(organization)}
                    </span>
                    <KeyboardArrowDown className="ml-auto" fontSize="small" />
                  </SidebarMenuButton>
                </DropdownMenuTrigger>
                <DropdownMenuContent
                  side="top"
                  align="center"
                  collisionPadding={8}
                  className="flex max-h-(--radix-dropdown-menu-content-available-height) w-(--radix-popper-anchor-width) min-w-[200px] flex-col"
                >
                  <Box flexDirection="column" minHeight={0} overflowY="auto">
                    {organizations.map((org) => (
                      <DropdownMenuItem
                        key={org.id}
                        className="flex flex-row items-center gap-x-2"
                        onClick={() => navigateToOrganization(org)}
                      >
                        <Avatar
                          name={getOrganizationDisplayName(org)}
                          avatar_url={org.avatar_url}
                          className="h-6 w-6"
                        />
                        <span className="min-w-0 truncate">
                          {getOrganizationDisplayName(org)}
                        </span>
                      </DropdownMenuItem>
                    ))}
                    {signInOrganizations.map((org) => (
                      <DropdownMenuItem
                        key={org.id}
                        className="flex flex-row items-center gap-x-2"
                        onClick={() => signInToOrganization(org)}
                      >
                        <Avatar
                          name={getOrganizationDisplayName(org)}
                          avatar_url={org.avatar_url}
                          className="h-6 w-6"
                        />
                        <span className="min-w-0 truncate">
                          {getOrganizationDisplayName(org)}
                        </span>
                        <span className="dark:bg-polar-700 ml-auto flex shrink-0 items-center gap-x-1 rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-500 dark:text-gray-400">
                          {org.requires_sso ? (
                            <>
                              <LockOutlined fontSize="inherit" />
                              SSO
                            </>
                          ) : (
                            'Sign in'
                          )}
                        </span>
                      </DropdownMenuItem>
                    ))}
                  </Box>
                  <DropdownMenuSeparator />
                  {!currentUser?.organization_scoped && (
                    <DropdownMenuItem
                      onClick={() =>
                        CONFIG.IS_SANDBOX
                          ? router.push('/onboarding/sandbox')
                          : router.push('/onboarding/business')
                      }
                    >
                      New Organization
                    </DropdownMenuItem>
                  )}
                  {!CONFIG.IS_SANDBOX && (
                    <DropdownMenuItem
                      onClick={() =>
                        router.push('https://sandbox.polar.sh/start')
                      }
                    >
                      Go to Sandbox
                    </DropdownMenuItem>
                  )}
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={logout}>Logout</DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </SidebarMenuItem>
          </SidebarMenu>
        )}
      </SidebarFooter>
    </Sidebar>
  )
}
