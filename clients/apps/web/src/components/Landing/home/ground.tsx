import { Text } from '@polar-sh/orbit'
import { ArrowRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import type { PropsWithChildren, ReactNode } from 'react'
import { twMerge } from 'tailwind-merge'
import { DisplayTitle } from '../DisplayTitle'

/** A narrow column for what a section says, and the rest of the width for what it shows. */
export const SPLIT = 'grid grid-cols-1 gap-x-3 gap-y-10 lg:grid-cols-[1fr_3fr]'

/** A section of the page, opened by a hairline unless it follows a full card. */
export const Ground = ({
  id,
  ruled = true,
  className,
  children,
}: PropsWithChildren<{ id?: string; ruled?: boolean; className?: string }>) => (
  <section
    id={id}
    className={twMerge(
      'w-full scroll-mt-16 py-16 text-[#111112] md:py-24',
      ruled && 'border-t border-[#ececec]',
      className,
    )}
  >
    {children}
  </section>
)

/** What a section says in the narrow column, staying in view beside what it shows. */
export const TitledGround = ({
  id,
  title,
  body,
  ruled,
  className,
  children,
}: PropsWithChildren<{
  id?: string
  title: ReactNode
  body?: ReactNode
  ruled?: boolean
  className?: string
}>) => (
  <Ground id={id} ruled={ruled} className={className}>
    <div className={SPLIT}>
      <div className="flex flex-col items-start gap-6 self-start lg:sticky lg:top-24 lg:pr-6">
        <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
          {title}
        </DisplayTitle>
        {body}
      </div>
      <div className="min-w-0">{children}</div>
    </div>
  </Ground>
)

/** A link to a page of this site. The docs are served by another app, so those load as a new page. */
export const PageLink = ({
  href,
  className,
  children,
}: PropsWithChildren<{ href: string; className?: string }>) =>
  href.startsWith('/docs') ? (
    <a href={href} className={className}>
      {children}
    </a>
  ) : (
    <Link href={href} prefetch className={className}>
      {children}
    </Link>
  )

/** The way to more on a subject: a soft pill, with its arrow in a circle of its own. It works on white and on ink. */
export const PillLink = ({ href, label }: { href: string; label: string }) => (
  <PageLink
    href={href}
    className="group inline-flex shrink-0 items-center gap-2.5 rounded-full bg-[#f4f4f4] py-1 pr-1 pl-3.5 text-[#111112] outline-offset-2 transition-colors hover:bg-[#ebebeb] focus-visible:outline-2 focus-visible:outline-[#0a3cff]"
  >
    <Text variant="default" as="span" color="inherit">
      {label}
    </Text>
    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-white">
      <span className="transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none">
        <ArrowRight size={12} />
      </span>
    </span>
  </PageLink>
)

/** One of a stack of links: a soft row of its own, with a name, a line about it, and an arrow in a circle that answers the pointer. */
export const RowLink = ({
  href,
  name,
  children,
}: PropsWithChildren<{ href: string; name: string }>) => (
  <li>
    <PageLink
      href={href}
      className="group flex items-center justify-between gap-6 rounded-xl bg-white py-3 pr-3 pl-5 outline-offset-2 transition-colors hover:bg-[#fafafa] focus-visible:outline-2 focus-visible:outline-[#0a3cff]"
    >
      <span className="flex min-w-0 flex-col gap-x-3 sm:flex-row sm:items-baseline">
        <Text variant="body" as="h3" color="inherit">
          {name}
        </Text>
        <Text variant="body" as="span" color="muted" wrap="pretty">
          {children}
        </Text>
      </span>
      <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-[#f4f4f4]">
        <span className="transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none">
          <ArrowRight size={14} />
        </span>
      </span>
    </PageLink>
  </li>
)
