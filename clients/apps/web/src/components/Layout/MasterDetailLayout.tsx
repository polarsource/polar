'use client'

import { m } from 'motion/react'
import { useSelectedLayoutSegment } from 'next/navigation'
import { twMerge } from 'tailwind-merge'

export const MasterDetailLayout = ({
  children,
  wrapperClassName,
  listView,
  detailView,
  placement = 'left',
  flush = false,
}: {
  children?: React.ReactNode
  wrapperClassName?: string
  listView?: React.ReactNode
  // A surface of its own beside the main card, on the far side from the list.
  detailView?: React.ReactNode
  placement?: 'left' | 'right'
  // Without padding or a width limit, so a page's compact header reaches the
  // card's edges and the page lays out what's below it.
  flush?: boolean
}) => {
  const isIndexPage = !useSelectedLayoutSegment()

  return (
    <m.div
      className={twMerge(
        'flex h-full w-full flex-row gap-x-2',
        placement === 'right' ? 'flex-row-reverse' : '',
      )}
      initial="initial"
      animate="animate"
      exit="exit"
    >
      {listView ? (
        <m.div
          variants={{
            initial: { opacity: 0 },
            animate: { opacity: 1, transition: { duration: 0.3 } },
            exit: { opacity: 0, transition: { duration: 0.3 } },
          }}
          className={twMerge(
            'dark:bg-polar-900 dark:border-polar-800 h-full w-full overflow-y-hidden rounded-2xl border border-gray-200 bg-white md:max-w-[300px] md:shadow-xs xl:max-w-[320px]',
            isIndexPage ? 'mx-4 mt-4 md:mx-0 md:mt-0' : 'hidden md:block',
          )}
        >
          {listView}
        </m.div>
      ) : null}

      <div
        className={twMerge(
          'dark:md:bg-polar-900 dark:border-polar-800 relative flex w-full flex-col items-center rounded-2xl border-gray-200 px-4 md:overflow-y-auto md:border md:bg-white md:px-8 md:shadow-xs',
          flush && 'px-0 md:px-0',
          isIndexPage && 'hidden md:flex',
        )}
      >
        <m.div
          className={twMerge(
            'flex h-full w-full max-w-(--breakpoint-xl) flex-col',
            flush && 'max-w-none',
            wrapperClassName,
          )}
          variants={{
            initial: { opacity: 0 },
            animate: { opacity: 1, transition: { duration: 0.3 } },
            exit: { opacity: 0, transition: { duration: 0.3 } },
          }}
        >
          {children}
        </m.div>
      </div>
      {detailView}
    </m.div>
  )
}

export const MasterDetailLayoutContent = ({
  header,
  className,
  children,
}: {
  header?: React.ReactNode
  className?: string
  children?: React.ReactNode
}) => {
  return (
    <>
      {header && (
        <div className="flex w-full flex-col gap-x-8 gap-y-4 py-8 md:flex-row md:items-center md:justify-between md:py-8">
          {header}
        </div>
      )}

      <div className={twMerge('flex w-full flex-col pb-8', className)}>
        {children}
      </div>
    </>
  )
}
