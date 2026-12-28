'use client'

import { domAnimation, LazyMotion } from 'motion/react'
import * as m from 'motion/react-m'
import React, {
  FunctionComponent,
  MouseEvent,
  useCallback,
  useEffect,
  type JSX,
} from 'react'
import ReactDOM from 'react-dom'
import FocusLock from 'react-focus-lock'
import { twMerge } from 'tailwind-merge'
import { Button } from './Button'
import { X } from '../icons'
export interface ModalProps {
  title: string | JSX.Element
  isShown: boolean
  hide: () => void
  modalContent: JSX.Element
  className?: string
}

// Let focus escape into iframes rendered outside the modal (e.g. Stripe's 3D
// Secure challenge, which Stripe injects at the document root). Without this the
// focus lock yanks focus back into the modal, making the challenge's inputs
// uninteractable. Returning false tells the lock to ignore the element; every
// other element stays trapped as usual.
const allowFocusInIframes = (activeElement: HTMLElement) =>
  activeElement.tagName !== 'IFRAME'

export const Modal: FunctionComponent<ModalProps> = ({
  title,
  isShown,
  hide,
  modalContent,
  className,
}) => {
  const ref = React.useRef<HTMLDivElement>(null)

  const onKeyDown = useCallback(
    (event: React.KeyboardEvent) => {
      const contains = ref.current?.contains(event.target as Node)

      if (event.keyCode === 27 && isShown && contains) {
        hide()
      }
    },
    [hide, isShown],
  )

  useEffect(() => {
    if (isShown) {
      document.body.style.overflow = 'hidden'
    } else {
      document.body.style.overflow = 'unset'
    }
  }, [isShown, hide])

  const onInnerClick = (e: MouseEvent) => {
    e.stopPropagation()
  }

  const modal = (
    <FocusLock whiteList={allowFocusInIframes}>
      <div
        ref={ref}
        className="fixed top-0 right-0 bottom-0 left-0 z-50 overflow-hidden focus-within:outline-none dark:text-white"
        aria-modal
        tabIndex={-1}
        role="dialog"
        onKeyDown={onKeyDown}
      >
        <div
          className="flex h-full flex-col items-center bg-black/70 p-2 md:w-full"
          onClick={(e) => {
            e.preventDefault()
            e.stopPropagation()
            hide()
          }}
        >
          <div className="block h-20 w-2 lg:max-h-[10%] lg:grow-2" />
          <m.div
            className={twMerge(
              'dark:bg-polar-950 dark:border-polar-800 relative z-10 flex max-h-full w-full flex-col gap-y-1 overflow-x-hidden overflow-y-auto rounded-3xl bg-gray-100 p-1 shadow-sm lg:w-[800px] lg:max-w-full dark:border',
              className,
            )}
            initial={{ opacity: 0, scale: 0.99 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.1, ease: 'easeInOut' }}
            onClick={onInnerClick}
          >
            <div className="flex flex-row items-center justify-between pt-1 pr-1 pb-0 pl-4 text-sm">
              <span className="dark:text-polar-500 text-gray-500">{title}</span>
              <Button
                variant="ghost"
                size="sm"
                className="dark:text-polar-500 dark:hover:text-polar-400 size-8 rounded-full text-gray-500 hover:text-gray-600"
                onClick={hide}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
            <div className="dark:bg-polar-900 flex flex-col overflow-y-auto rounded-[20px] bg-white">
              {modalContent}
            </div>
          </m.div>
        </div>
      </div>
    </FocusLock>
  )

  return isShown
    ? ReactDOM.createPortal(
        <LazyMotion features={domAnimation}>{modal}</LazyMotion>,
        document.body,
      )
    : null
}
