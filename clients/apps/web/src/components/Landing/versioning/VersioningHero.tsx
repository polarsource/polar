'use client'

import { type ReactNode, useEffect, useRef, useState } from 'react'
import { useScrollShift } from '../home/useScrollShift'
import { ConfigDiff } from './ConfigDiff'

/**
 * The stage is drawn at a fixed size and scaled to the column, so the three panels keep their proportions. A phone
 * gets a narrower drawing without the list of versions.
 */
const WIDE = { width: 1280, height: 540 }
const COMPACT = { width: 700, height: 690 }
const COMPACT_BELOW = 768

const VERSIONS = [
  { name: 'Version 3', summary: '2 changes', current: true },
  { name: 'Version 2', summary: '1 change' },
  { name: 'Version 1', summary: 'First catalog' },
]

const LIST_DRIFT = 0.07
const VERSION_DRIFT = -0.08

const REVEAL =
  'opacity-0 transition-opacity duration-300 ease-out group-data-[ready]:opacity-100 motion-reduce:transition-none'

const Rim = ({
  glint = false,
  children,
}: {
  glint?: boolean
  children: ReactNode
}) => (
  <div className="dark:bg-polar-800 relative overflow-hidden rounded-[9px] bg-gray-200 p-px">
    {glint ? (
      <div className="pointer-events-none absolute top-1/2 left-1/2 aspect-square w-[150%] -translate-x-1/2 -translate-y-1/2 [animation:glint_16s_linear_infinite] bg-[conic-gradient(from_-82deg,transparent_0deg,transparent_338deg,rgba(255,255,255,0.28)_352deg,transparent_360deg)] motion-reduce:hidden" />
    ) : null}
    <div className="relative">{children}</div>
  </div>
)

/** The catalog's versions as the dashboard lists them, newest first. */
const VersionList = () => (
  <div className="dark:bg-polar-900 flex w-full flex-col rounded-lg bg-gray-50 text-sm">
    <div className="dark:border-polar-800 border-b border-gray-200 px-6 py-4">
      Versions
    </div>
    <ol className="flex flex-col gap-1 p-3">
      {VERSIONS.map((version) => (
        <li
          key={version.name}
          className={`flex flex-col rounded-md px-3 py-2 ${version.current ? 'dark:bg-polar-800 bg-gray-200' : ''}`}
        >
          <span
            className={
              version.current ? '' : 'dark:text-polar-400 text-gray-600'
            }
          >
            {version.name}
          </span>
          <span className="dark:text-polar-500 text-gray-500">
            {version.summary}
          </span>
        </li>
      ))}
    </ol>
  </div>
)

const TONE = { changed: 'bg-amber-500', added: 'bg-emerald-500' } as const

const CHANGES: {
  group: string
  name: string
  status: keyof typeof TONE
  fields: { label: string; before?: string; after: string }[]
}[] = [
  {
    group: 'Products',
    name: 'Pro',
    status: 'changed',
    fields: [
      { label: 'Price', before: '$29.00', after: '$39.00' },
      { label: 'Benefits', after: 'Priority support' },
    ],
  },
  {
    group: 'Benefits',
    name: 'Priority support',
    status: 'added',
    fields: [{ label: 'Note', after: 'Replies within four hours' }],
  },
]

/** The version the edit became: what changed, field by field. */
const VersionCard = () => (
  <div className="dark:bg-polar-900 flex w-full flex-col rounded-lg bg-gray-50 text-sm">
    <div className="dark:border-polar-800 flex items-center justify-between gap-4 border-b border-gray-200 px-6 py-4">
      <span>Version 3</span>
      <span className="dark:text-polar-500 text-gray-500">Current</span>
    </div>
    <div className="dark:divide-polar-800 flex flex-col divide-y divide-gray-200 px-6">
      {CHANGES.map((change) => (
        <div key={change.name} className="flex flex-col gap-3 py-5">
          <div className="flex items-center justify-between gap-4">
            <span>{change.name}</span>
            <span className="dark:text-polar-500 flex items-center gap-2 text-gray-500">
              <span
                className={`size-1.5 rounded-full ${TONE[change.status]}`}
              />
              <span className="capitalize">{change.status}</span>
            </span>
          </div>
          <dl className="flex flex-col gap-1.5">
            {change.fields.map((field) => (
              <div key={field.label} className="flex gap-4">
                <dt className="dark:text-polar-500 w-20 shrink-0 text-gray-500">
                  {field.label}
                </dt>
                <dd className="flex min-w-0 gap-2">
                  {field.before ? (
                    <span className="dark:text-polar-500 text-gray-500 line-through">
                      {field.before}
                    </span>
                  ) : null}
                  <span>{field.after}</span>
                </dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
    </div>
  </div>
)

/**
 * The page's hero figure: the edit to polar.config.ts in front, the version it became over its right edge, and the
 * catalog's list of versions behind on the left. The outer two drift a little against the editor as the page scrolls.
 */
export const VersioningHero = () => {
  const stage = useRef<HTMLDivElement>(null)
  const [compact, setCompact] = useState(false)
  const design = compact ? COMPACT : WIDE
  useScrollShift(stage)

  useEffect(() => {
    const el = stage.current
    if (!el) return
    const fit = () => {
      const width = el.clientWidth
      const narrow = width < COMPACT_BELOW
      setCompact(narrow)
      el.style.setProperty(
        '--scale',
        String(width / (narrow ? COMPACT : WIDE).width),
      )
      el.dataset.ready = ''
    }
    fit()
    const observer = new ResizeObserver(fit)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  return (
    <div
      ref={stage}
      role="img"
      aria-label="An edit to polar.config.ts that raises the Pro price and adds a benefit, beside Version 3 of the catalog listing the same changes field by field"
      className="group relative w-full"
      style={{ aspectRatio: `${design.width} / ${design.height}` }}
    >
      <div
        aria-hidden="true"
        className="absolute top-0 left-0 origin-top-left"
        style={{
          width: design.width,
          height: design.height,
          scale: 'var(--scale, 1)',
        }}
      >
        {compact ? null : (
          <div
            className={`absolute top-[120px] left-[40px] w-[260px] will-change-transform dark:brightness-75 ${REVEAL}`}
            style={{ translate: `0 calc(var(--shift, 0px) * ${LIST_DRIFT})` }}
          >
            <Rim>
              <VersionList />
            </Rim>
          </div>
        )}
        <div
          className={`absolute shadow-2xl shadow-black/10 dark:shadow-black/60 ${REVEAL} ${compact ? 'top-0 left-0 w-[580px]' : 'top-[30px] left-[240px] w-[660px]'}`}
        >
          <Rim glint>
            <ConfigDiff />
          </Rim>
        </div>
        <div
          className={`absolute shadow-2xl shadow-black/10 will-change-transform dark:shadow-black/60 ${REVEAL} ${compact ? 'top-[300px] left-[300px] w-[400px]' : 'top-[130px] left-[820px] w-[420px]'}`}
          style={{ translate: `0 calc(var(--shift, 0px) * ${VERSION_DRIFT})` }}
        >
          <Rim>
            <VersionCard />
          </Rim>
        </div>
      </div>
    </div>
  )
}
