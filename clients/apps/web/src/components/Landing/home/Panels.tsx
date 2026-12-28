import { StaticImage } from '@/components/Image/StaticImage'
import { Text } from '@polar-sh/orbit'
import { ArrowRight } from '@polar-sh/orbit/icons'
import type { ComponentType } from 'react'
import { twMerge } from 'tailwind-merge'
import { PageLink, PROSE } from './ground'
import { Light } from './Light'

interface PanelBase {
  name: string
  body: string
  href: string
  early?: boolean
  soon?: boolean
}

interface PreviewPanel extends PanelBase {
  /** The backdrop, by file name. Left out, the panel is a flat gray. */
  light?: string
  /** The piece of the product it shows over its light. */
  Preview: ComponentType
}

interface RenderPanel extends PanelBase {
  /** A rendered picture that fills the panel. */
  render: string
  /** Which part of the picture stays in view when the panel crops it. */
  position: string
  /** Set when the picture has detail where the caption goes, so more of it is faded out there. */
  busy?: boolean
}

/** A panel still waiting for its picture. */
type PlaceholderPanel = PanelBase

export type Panel = PreviewPanel | RenderPanel | PlaceholderPanel

const COLUMNS = {
  /** An odd one out takes the first row to itself. */
  2: 'md:grid-cols-2 md:[&>li:first-child:nth-last-child(odd)]:col-span-2',
  3: 'md:grid-cols-3',
}

const Caption = ({
  name,
  body,
  early = false,
  soon = false,
  bright = false,
}: PanelBase & { bright?: boolean }) => (
  <span className="relative flex items-end justify-between gap-6 p-6">
    <span className="flex max-w-xs flex-col gap-1">
      <span className="flex gap-2">
        <Text variant="heading-xxs" as="h3" color="inherit">
          {name}
        </Text>
        {early || soon ? (
          <span className="opacity-70">
            <Text variant="heading-xxs" as="span" color="inherit">
              {soon ? 'Coming soon' : 'Early access'}
            </Text>
          </span>
        ) : null}
      </span>
      <span
        className={twMerge(
          PROSE,
          '*:block md:min-h-[3.25rem]',
          bright ? 'opacity-90' : 'opacity-75',
        )}
      >
        <Text variant="body" as="span" color="inherit" wrap="balance">
          {body}
        </Text>
      </span>
    </span>
    <span
      className={twMerge(
        'pb-0.5 transition-[opacity,translate] group-hover:translate-x-1 group-hover:opacity-100 motion-reduce:transition-none',
        bright ? 'opacity-90' : 'opacity-75',
      )}
    >
      <ArrowRight size={18} />
    </span>
  </span>
)

const FOCUS =
  'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff]'

const PanelLink = (panel: Panel) =>
  'render' in panel ? (
    <li className="flex min-w-0">
      <PageLink
        href={panel.href}
        className={`group relative flex min-h-[26rem] w-full flex-col justify-end overflow-hidden rounded-lg bg-[#d4d4d4] text-white md:min-h-[30rem] ${FOCUS}`}
      >
        <StaticImage
          src={panel.render}
          unoptimized
          alt=""
          fill
          sizes="(min-width: 768px) 40vw, 100vw"
          className="object-cover"
          style={{ objectPosition: panel.position }}
        />
        <span
          aria-hidden
          className={twMerge(
            'absolute inset-x-0 bottom-0 h-1/2 bg-linear-to-t to-transparent',
            panel.busy
              ? 'from-[#9c9c9c] via-[#9c9c9c]/90 via-50%'
              : 'from-[#9c9c9c]/90',
          )}
        />
        <Caption {...panel} bright />
      </PageLink>
    </li>
  ) : !('Preview' in panel) ? (
    <li className="flex min-w-0">
      <PageLink
        href={panel.href}
        className={`group flex min-h-[26rem] w-full flex-col justify-end rounded-lg bg-[#ececec] text-[#111112] md:min-h-[30rem] ${FOCUS}`}
      >
        <Caption {...panel} />
      </PageLink>
    </li>
  ) : (
    <li className="flex min-w-0">
      <PageLink
        href={panel.href}
        className={`group flex min-h-[26rem] w-full rounded-lg md:min-h-[30rem] ${panel.light ? 'text-white' : 'bg-[#f4f4f4] text-[#111112]'} ${FOCUS}`}
      >
        {/* Clipped as one, so the light does not show through along the edges of the window. */}
        <div className="relative flex w-full min-w-0 flex-col justify-between [mask-image:linear-gradient(#000,#000)] [clip-path:inset(0_round_var(--radius-lg))]">
          {panel.light ? (
            <Light name={panel.light} sizes="(min-width: 768px) 50vw, 100vw" />
          ) : null}
          <div
            className={twMerge(
              'relative flex grow pl-6',
              !panel.light && '*:bg-white!',
            )}
          >
            <panel.Preview />
          </div>
          <Caption {...panel} />
        </div>
      </PageLink>
    </li>
  )

/** A grid of tall panels, each a piece of the product over soft light with the feature it shows at the foot, and all of it a link. */
export const Panels = ({
  panels,
  columns,
}: {
  panels: Panel[]
  columns: keyof typeof COLUMNS
}) => (
  <ul className={`grid gap-6 ${COLUMNS[columns]}`}>
    {panels.map((panel) => (
      <PanelLink key={panel.name} {...panel} />
    ))}
  </ul>
)
