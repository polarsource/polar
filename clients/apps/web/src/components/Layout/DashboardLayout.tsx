'use client'

import LogoIcon from '@/components/Brand/logos/LogoIcon'
import { Modal } from '@polar-sh/orbit'
import { useModal } from '@/components/Modal/useModal'
import { useAuth } from '@/hooks/auth'
import { useOptionalDashboardOrganization } from '@/hooks/dashboardOrganization'
import { CONFIG } from '@/utils/config'
import { setLastVisitedEnv, setLastVisitedOrg } from '@/utils/cookies'
import { ViewSidebarOutlined } from '@polar-sh/orbit/icons'
import { Button } from '@polar-sh/orbit'
import { SidebarTrigger } from '@polar-sh/ui/components/atoms/Sidebar'
import { m } from 'motion/react'
import { usePathname } from 'next/navigation'
import { PropsWithChildren, useEffect, useRef, type JSX } from 'react'
import { twMerge } from 'tailwind-merge'
import { useRoute } from '../Navigation/useRoute'
import { DashboardSidebar } from './Dashboard/DashboardSidebar'
import { type DashboardBreadcrumb, DashboardHeader } from './DashboardHeader'
import TopbarRight from './Public/TopbarRight'

const DashboardLayout = (
  props: PropsWithChildren<{
    type?: 'organization' | 'account'
    className?: string
  }>,
) => {
  const organization = useOptionalDashboardOrganization()

  useEffect(() => {
    setLastVisitedEnv(CONFIG.IS_SANDBOX ? 'sandbox' : 'production')
    if (organization) {
      setLastVisitedOrg(organization.slug)
    }
  }, [organization])

  return (
    <div className="relative flex h-full w-full flex-col bg-white md:flex-row md:bg-gray-100 md:p-2 dark:bg-transparent">
      <MobileNav />
      <div className="hidden md:flex">
        <DashboardSidebar organization={organization} type={props.type} />
      </div>
      <div
        className={twMerge(
          'relative flex h-full min-w-0 flex-1 flex-col',
          props.className,
        )}
      >
        {/* On large devices, scroll here. On small devices the _document_ is the only element that should scroll. */}
        <main className="relative flex min-h-0 min-w-0 grow flex-col">
          {props.children}
        </main>
      </div>
    </div>
  )
}

export default DashboardLayout

const MobileNav = () => {
  const { currentUser } = useAuth()

  const header = (
    <div className="dark:bg-polar-900 sticky top-0 right-0 left-0 flex w-full flex-row items-center justify-between bg-gray-50 p-4">
      {/* oxlint-disable-next-line @next/next/no-html-link-for-pages */}
      <a
        href="/"
        className="shrink-0 items-center font-semibold text-black dark:text-white"
      >
        <LogoIcon className="h-8 w-8" />
      </a>

      <div className="flex flex-row items-center gap-x-6">
        <TopbarRight authenticatedUser={currentUser} />
        <SidebarTrigger />
      </div>
    </div>
  )

  return (
    <div className="dark:bg-polar-900 relative z-20 flex w-screen flex-col items-center justify-between bg-gray-50 md:hidden">
      {header}
    </div>
  )
}

export interface DashboardBodyProps {
  children?: React.ReactNode
  className?: string
  wrapperClassName?: string
  title?: JSX.Element | string | null
  contextView?: React.ReactNode
  contextViewClassName?: string
  contextViewPlacement?: 'left' | 'right'
  contextViewTitle?: string
  header?: JSX.Element
  titleActions?: React.ReactNode
  wide?: boolean
  /** Removes the horizontal padding so the content reaches the card edges. */
  flush?: boolean
  detailView?: React.ReactNode
  /** `compact` puts the title in a bar along the top, `header` at its right. */
  variant?: 'default' | 'compact'
  /** Compact only: the pages above this one, shown ahead of the title. */
  parents?: DashboardBreadcrumb[]
  /** Compact only: shown right beside the title. */
  titleAccessory?: React.ReactNode
}

export const DashboardBody = ({
  children,
  className,
  wrapperClassName,
  title,
  contextView,
  contextViewClassName,
  contextViewPlacement = 'right',
  contextViewTitle = 'Details',
  header,
  titleActions,
  wide = false,
  flush = false,
  detailView,
  variant = 'default',
  parents,
  titleAccessory,
}: DashboardBodyProps) => {
  const compact = variant === 'compact'
  const { currentRoute, currentSubRoute } = useRoute()

  const current = currentSubRoute ?? currentRoute

  const parsedTitle = title ?? current?.title

  const pathname = usePathname()
  const {
    isShown: isContextShown,
    show: showContext,
    hide: hideContext,
  } = useModal()
  const lastPathnameRef = useRef(pathname)

  useEffect(() => {
    if (lastPathnameRef.current !== pathname) {
      lastPathnameRef.current = pathname
      hideContext()
    }
  }, [pathname, hideContext])

  return (
    <m.div
      className={twMerge(
        'flex h-full w-full flex-row gap-x-2',
        contextViewPlacement === 'left' ? 'flex-row-reverse' : '',
      )}
      initial="initial"
      animate="animate"
      exit="exit"
    >
      {contextViewPlacement === 'left' && detailView}
      <div
        className={twMerge(
          'dark:bg-polar-900 dark:border-polar-800 relative flex min-w-0 flex-2 flex-col items-center rounded-2xl border-gray-200 bg-white md:overflow-y-auto md:border md:shadow-xs',
          flush || compact ? '' : 'px-4 md:px-8',
        )}
      >
        {compact && (
          <DashboardHeader
            title={title ?? current?.title}
            parents={parents}
            accessory={titleAccessory}
            actions={
              (header || contextView) && (
                <>
                  {header}
                  {contextView && (
                    <Button
                      size="icon"
                      variant="secondary"
                      className="h-8 w-8 md:hidden"
                      onClick={showContext}
                      aria-label={`Open ${contextViewTitle}`}
                    >
                      <ViewSidebarOutlined fontSize="small" />
                    </Button>
                  )}
                </>
              )
            }
          />
        )}
        <div
          className={twMerge(
            'flex h-full w-full flex-col gap-8 pt-8',
            compact && 'pt-6',
            compact && !flush && 'px-4 md:px-8',
            wrapperClassName,
            wide ? '' : 'max-w-(--breakpoint-xl)',
          )}
        >
          {!compact && (title !== null || !!header || contextView) && (
            <div
              className={twMerge(
                'flex flex-col gap-y-4 md:flex-row md:items-center md:justify-between md:gap-x-4',
                flush ? 'px-4 md:px-8' : '',
              )}
            >
              {(title !== null || contextView || titleActions) && (
                <div className="flex items-center gap-x-2 md:contents">
                  {title !== null &&
                    (!title || typeof parsedTitle === 'string' ? (
                      <h4 className="text-2xl font-medium whitespace-nowrap dark:text-white">
                        {title ?? current?.title}
                      </h4>
                    ) : (
                      parsedTitle
                    ))}
                  {titleActions && (
                    <div className="ml-auto flex items-center gap-x-2 md:hidden">
                      {titleActions}
                    </div>
                  )}
                  {contextView && (
                    <Button
                      size="icon"
                      variant="secondary"
                      className={twMerge(
                        'h-8 w-8 md:hidden',
                        titleActions ? '' : 'ml-auto',
                      )}
                      onClick={showContext}
                      aria-label={`Open ${contextViewTitle}`}
                    >
                      <ViewSidebarOutlined fontSize="small" />
                    </Button>
                  )}
                </div>
              )}

              {header}
            </div>
          )}

          <m.div
            className={twMerge('flex w-full flex-col pb-8', className)}
            variants={{
              initial: { opacity: 0 },
              animate: { opacity: 1, transition: { duration: 0.3 } },
              exit: { opacity: 0, transition: { duration: 0.3 } },
            }}
          >
            {children}
          </m.div>
        </div>
      </div>
      {contextView ? (
        <m.div
          variants={{
            initial: { opacity: 0 },
            animate: { opacity: 1, transition: { duration: 0.3 } },
            exit: { opacity: 0, transition: { duration: 0.3 } },
          }}
          className={twMerge(
            'dark:bg-polar-900 dark:border-polar-800 hidden w-full flex-1 overflow-y-auto rounded-2xl border border-gray-200 bg-white md:block md:max-w-[320px] md:shadow-xs xl:max-w-[440px]',
            contextViewClassName,
          )}
        >
          {contextView}
        </m.div>
      ) : null}
      {contextViewPlacement === 'right' && detailView}
      {contextView && (
        <Modal
          title={contextViewTitle}
          isShown={isContextShown}
          hide={hideContext}
          modalContent={<div>{contextView}</div>}
        />
      )}
    </m.div>
  )
}
