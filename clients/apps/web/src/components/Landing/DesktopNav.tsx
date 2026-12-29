'use client'

import { AuthModal } from '@/components/Auth/AuthModal'
import GetStartedButton from '@/components/Auth/GetStartedButton'
import { PolarLogotype } from '@/components/Layout/Public/PolarLogotype'
import { useModal } from '@/components/Modal/useModal'
import { usePostHog } from '@/hooks/posthog'
import { Button, Modal, Text } from '@polar-sh/orbit'
import { ChevronDown, ChevronUp } from '@polar-sh/orbit/icons'
import { twMerge } from 'tailwind-merge'
import { navMenus } from './desktopNavigation'
import { NavMenuPanel } from './NavMenuPanel'
import { useNavMenus } from './useNavMenus'

export const LandingPageDesktopNavigation = () => {
  const posthog = usePostHog()
  const { isShown: isModalShown, hide: hideModal, show: showModal } = useModal()
  const { nav, openId, followed, show, rest, follow } = useNavMenus()

  const onLoginClick = () => {
    posthog.capture('global:user:login:click')
    show(null)
    showModal()
  }

  return (
    <>
      <nav
        ref={nav}
        className="hidden w-full md:block"
        onMouseLeave={() => show(null)}
        onBlur={({ currentTarget, relatedTarget }) => {
          if (relatedTarget && !currentTarget.contains(relatedTarget)) {
            show(null)
          }
        }}
        onKeyDown={({ key, currentTarget }) => {
          if (key !== 'Escape' || !openId) return
          currentTarget
            .querySelector<HTMLElement>('[aria-expanded="true"]')
            ?.focus()
          show(null)
        }}
      >
        <div className="relative bg-white px-12 py-4 text-[#111112]">
          <div className="mx-auto grid w-full max-w-7xl grid-cols-[1fr_auto_1fr] items-center">
            <div className="-ml-0.5 flex items-center">
              <PolarLogotype size={32} href="/" />
            </div>
            <ul className="flex items-center gap-0.5">
              {navMenus.map(({ id, title }) => {
                const isOpen = id === openId
                const Chevron = isOpen ? ChevronUp : ChevronDown
                return (
                  <li key={id}>
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      aria-controls={isOpen ? 'site-menu' : undefined}
                      onPointerEnter={({ pointerType }) => {
                        if (pointerType === 'mouse') rest(id)
                      }}
                      onClick={({ nativeEvent }) => {
                        const { pointerType } = nativeEvent as PointerEvent
                        // The pointer has already opened it by resting there.
                        show(isOpen && pointerType !== 'mouse' ? null : id)
                      }}
                      className={twMerge(
                        'flex cursor-pointer items-center gap-1 rounded-full px-2.5 py-2 transition-colors duration-200 focus-visible:outline-2 focus-visible:outline-[#0a3cff] [&>span]:font-medium!',
                        openId && !isOpen && 'text-[#8a8b8d]',
                      )}
                    >
                      <Text variant="body" as="span" color="inherit">
                        {title}
                      </Text>
                      <Chevron
                        size={14}
                        className={isOpen ? '' : 'text-[#8a8b8d]'}
                      />
                    </button>
                  </li>
                )
              })}
            </ul>
            <div className="flex items-center justify-end gap-4">
              <Button
                onClick={onLoginClick}
                variant="ghost"
                className="rounded-full"
              >
                Sign in
              </Button>
              <GetStartedButton size="default" condensed />
            </div>
          </div>
        </div>
        <NavMenuPanel
          menu={navMenus.find(({ id }) => id === openId)}
          followed={followed}
          onFollow={follow}
        />
      </nav>
      <Modal
        title="Sign in"
        isShown={isModalShown}
        hide={hideModal}
        modalContent={<AuthModal />}
        className="lg:w-full lg:max-w-[480px]"
      />
    </>
  )
}
