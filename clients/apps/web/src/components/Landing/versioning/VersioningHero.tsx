'use client'

import { type ReactNode, useEffect, useRef, useState } from 'react'
import { useScrollShift } from '../home/useScrollShift'
import { ConfigDiff } from './ConfigDiff'
import { DiffTable } from './DiffFigure'
import { BENEFITS, PRODUCTS, VERSIONS } from './VersionPanel'

/**
 * The stage is drawn at a fixed size and scaled to the column, so the three panels keep their proportions. A phone
 * gets a narrower drawing without the list of versions.
 */
const WIDE = { width: 1280, height: 540 }
const COMPACT = { width: 700, height: 690 }
const COMPACT_BELOW = 768

const LIST_DRIFT = 0.04
const VERSION_DRIFT = -0.05

const REVEAL =
  'opacity-0 transition-opacity duration-[2000ms] ease-out group-data-[ready]:opacity-100 motion-reduce:transition-none'

const Rim = ({
  glint = false,
  children,
}: {
  glint?: boolean
  children: ReactNode
}) => (
  <div className="dark:bg-polar-800 relative overflow-hidden rounded-[9px] bg-gray-200 p-px">
    {glint ? (
      <div className="pointer-events-none absolute top-1/2 left-1/2 aspect-square w-[150%] -translate-x-1/2 -translate-y-1/2 [animation:glint_16s_linear_infinite] bg-[conic-gradient(from_0deg,transparent_0deg,transparent_338deg,rgba(255,255,255,0.45)_352deg,transparent_360deg)] motion-reduce:hidden" />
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

/** The version the edit became: what changed, field by field. */
export const VersionCard = () => (
  <div className="dark:bg-polar-900 flex w-full flex-col rounded-lg bg-gray-50 text-sm">
    <div className="dark:border-polar-800 flex items-center justify-between gap-4 border-b border-gray-200 px-6 py-4">
      <span>Version 3</span>
      <span className="dark:text-polar-500 flex items-center gap-2 text-gray-500">
        <span className="size-2 rounded-full bg-emerald-500" />
        Current
      </span>
    </div>
    <div className="flex flex-col gap-8 p-6">
      <DiffTable title="Products" items={PRODUCTS} />
      <DiffTable title="Benefits" items={BENEFITS} />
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
            className={`absolute top-[120px] left-[40px] w-[260px] brightness-75 will-change-transform ${REVEAL} delay-300`}
            style={{ translate: `0 calc(var(--shift, 0px) * ${LIST_DRIFT})` }}
          >
            <Rim>
              <VersionList />
            </Rim>
          </div>
        )}
        <div
          className={`absolute shadow-2xl shadow-black/60 ${REVEAL} delay-700 ${compact ? 'top-0 left-0 w-[580px]' : 'top-[30px] left-[240px] w-[660px]'}`}
        >
          <Rim glint>
            <ConfigDiff />
          </Rim>
        </div>
        <div
          className={`absolute shadow-2xl shadow-black/60 will-change-transform ${REVEAL} delay-1000 ${compact ? 'top-[300px] left-[300px] w-[400px]' : 'top-[130px] left-[820px] w-[420px]'}`}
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
