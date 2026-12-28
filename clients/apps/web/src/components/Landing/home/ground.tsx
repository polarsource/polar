import { Text } from '@polar-sh/orbit'
import { ArrowRight } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import type { PropsWithChildren, ReactNode } from 'react'
import { twMerge } from 'tailwind-merge'
import { DisplayTitle } from '../DisplayTitle'

/** The title of a section on the homepage. */
export const SECTION_TITLE = 'clamp(1.75rem, 2.7vw, 2.5rem)'

/** Running text on the homepage, a step up from Orbit's body. Put it on the parent of the text. */
export const PROSE =
  '[&>:is(p,span,h3)]:text-[1.0625rem]! [&>:is(p,span,h3)]:leading-[1.45]! md:[&>:is(p,span,h3)]:text-[1.125rem]!'

/** A narrow column for what a section says, and the rest of the width for what it shows. */
export const SPLIT = 'grid grid-cols-1 gap-x-3 gap-y-10 lg:grid-cols-[1fr_3fr]'

/** A section of the page, with air under it. */
export const Ground = ({
  id,
  className,
  children,
}: PropsWithChildren<{ id?: string; className?: string }>) => (
  <section
    id={id}
    className={twMerge(
      'w-full scroll-mt-16 pb-20 text-[#111112] md:pb-36',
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
  className,
  large = false,
  children,
}: PropsWithChildren<{
  id?: string
  title: ReactNode
  body?: ReactNode
  className?: string
  /** The type of the homepage, and a wider column to hold it. */
  large?: boolean
}>) => (
  <Ground id={id} className={className}>
    <div className={twMerge(SPLIT, large && 'lg:grid-cols-[1fr_2fr]')}>
      <div
        className={twMerge(
          'flex flex-col items-start gap-6 self-start lg:sticky lg:top-24 lg:pr-6',
          large && PROSE,
        )}
      >
        <DisplayTitle
          as="h2"
          size={large ? SECTION_TITLE : 'clamp(1.5rem, 1.9vw, 1.75rem)'}
        >
          {title}
        </DisplayTitle>
        {body}
      </div>
      <div className="min-w-0">{children}</div>
    </div>
  </Ground>
)

/** What a section says across the top, the title on one side and the rest on the other, above something as wide as the page. */
export const WideGround = ({
  id,
  title,
  body,
  long = false,
  children,
}: PropsWithChildren<{
  id?: string
  title: ReactNode
  body?: ReactNode
  /** A wider measure, for a body of several sentences. */
  long?: boolean
}>) => (
  <Ground id={id}>
    <div className="grid gap-x-3 gap-y-6 pb-10 md:pb-14 lg:grid-cols-2">
      <DisplayTitle as="h2" size={SECTION_TITLE}>
        {title}
      </DisplayTitle>
      <div
        className={twMerge(
          'flex max-w-md flex-col items-start gap-6',
          long && 'max-w-xl',
          PROSE,
        )}
      >
        {body}
      </div>
    </div>
    {children}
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

/** One of a few links side by side: a name with an arrow that answers the pointer, and a line about it. */
export const RowLink = ({
  href,
  name,
  children,
}: PropsWithChildren<{ href: string; name: string }>) => (
  <li>
    <PageLink
      href={href}
      className={`group flex flex-col gap-1 rounded-sm outline-offset-4 focus-visible:outline-2 focus-visible:outline-[#0a3cff] ${PROSE}`}
    >
      <span className={`flex items-center gap-2 ${PROSE}`}>
        <Text variant="body" as="h3" color="inherit">
          {name}
        </Text>
        <span className="text-[#8a8b8d] transition-[translate,color] group-hover:translate-x-0.5 group-hover:text-[#111112] motion-reduce:transition-none">
          <ArrowRight size={14} />
        </span>
      </span>
      <Text variant="body" as="span" color="muted" wrap="pretty">
        {children}
      </Text>
    </PageLink>
  </li>
)
