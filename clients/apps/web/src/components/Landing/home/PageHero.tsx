import { Text } from '@polar-sh/orbit'
import type { PropsWithChildren, ReactNode } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { Ground } from './ground'

interface PageHeroProps {
  /** The first line of the headline, set in gray. */
  lead: string
  title: string
  /** A line under the headline that says it plainly. */
  body?: ReactNode
  /** Buttons under the headline. */
  actions?: ReactNode
}

/** How a page opens: two centred lines, the way in, and a wide card under them when it has children. */
export const PageHero = ({
  lead,
  title,
  body,
  actions,
  children,
}: PropsWithChildren<PageHeroProps>) => (
  <Ground className="flex flex-col items-center gap-12 pt-12 pb-20 text-center md:pt-32 md:pb-36">
    <DisplayTitle size="clamp(2.5rem, 5vw, 4.5rem)">
      <span className="block pb-[0.12em] text-[#8a8b8d]">{lead}</span>{' '}
      <span className="block">{title}</span>
    </DisplayTitle>
    {body ? (
      <div className="-mt-4 max-w-xl text-[#6b6c6e]">
        <Text variant="heading-xxs" as="p" color="inherit" wrap="balance">
          {body}
        </Text>
      </div>
    ) : null}
    {actions ? (
      <div className="flex flex-wrap items-center justify-center gap-3">
        {actions}
      </div>
    ) : null}
    {children ? <div className="mt-8 w-full md:mt-16">{children}</div> : null}
  </Ground>
)
