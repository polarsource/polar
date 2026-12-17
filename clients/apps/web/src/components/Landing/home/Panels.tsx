import { Text } from '@polar-sh/orbit'
import { ArrowRight } from '@polar-sh/orbit/icons'
import type { ComponentType } from 'react'
import { PageLink } from './ground'
import { Light } from './Light'

export interface Panel {
  name: string
  body: string
  /** The backdrop, by file name. */
  light: string
  href: string
  early?: boolean
  /** The piece of the product it shows over its light. */
  Preview: ComponentType
}

const COLUMNS = {
  2: 'md:grid-cols-2',
  3: 'md:grid-cols-3',
}

const PanelLink = ({
  name,
  body,
  light,
  Preview,
  href,
  early = false,
}: Panel) => (
  <li className="flex min-w-0">
    <PageLink
      href={href}
      className="group flex min-h-[26rem] w-full rounded-lg text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff] md:min-h-[30rem]"
    >
      {/* Clipped as one, so the light does not show through along the edges of the window. */}
      <div className="relative flex w-full min-w-0 flex-col justify-between [mask-image:linear-gradient(#000,#000)] [clip-path:inset(0_round_var(--radius-lg))]">
        <Light name={light} sizes="(min-width: 768px) 50vw, 100vw" />
        <div className="relative flex grow pl-6">
          <Preview />
        </div>
        <span className="relative flex items-end justify-between gap-6 p-6">
          <span className="flex max-w-xs flex-col gap-1">
            <span className="flex gap-2">
              <Text variant="heading-xxs" as="h3" color="inherit">
                {name}
              </Text>
              {early ? (
                <span className="text-white/70">
                  <Text variant="heading-xxs" as="span" color="inherit">
                    Early access
                  </Text>
                </span>
              ) : null}
            </span>
            <span className="text-balance text-white/75 md:min-h-[3rem]">
              <Text variant="body" as="span" color="inherit" wrap="pretty">
                {body}
              </Text>
            </span>
          </span>
          <span className="pb-0.5 text-white/75 transition-[color,translate] group-hover:translate-x-1 group-hover:text-white motion-reduce:transition-none">
            <ArrowRight size={18} />
          </span>
        </span>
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
  <ul className={`grid gap-3 ${COLUMNS[columns]}`}>
    {panels.map((panel) => (
      <PanelLink key={panel.name} {...panel} />
    ))}
  </ul>
)
