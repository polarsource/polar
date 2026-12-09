import { Heading } from '@polar-sh/orbit'
import type { ReactNode } from 'react'

/** A ruled band of the page, as the usage billing page sets its sections. */
export const Section = ({ children }: { children: ReactNode }) => (
  <section className="dark:border-polar-800 w-full border-t border-gray-200 py-16 md:py-32">
    {children}
  </section>
)

export const SectionHead = ({
  title,
  description,
  center = false,
}: {
  title: string
  description?: string
  center?: boolean
}) => (
  <div
    className={`flex flex-col gap-6 ${center ? 'items-center text-center' : ''}`}
  >
    <Heading level={2} size="m" textWrap="balance">
      {title}
    </Heading>
    {description ? (
      <div className="max-w-xl">
        <Heading as="p" size="xxs" color="text-secondary" textWrap="pretty">
          {description}
        </Heading>
      </div>
    ) : null}
  </div>
)

/** A name and one line about it, under a hairline. */
export const Note = ({
  title,
  description,
  lead,
}: {
  title: string
  description: string
  lead?: ReactNode
}) => (
  <div className="dark:border-polar-800 flex flex-col gap-1 border-t border-gray-200 py-5">
    <dt className="flex items-center gap-3 text-base">
      {lead}
      {title}
    </dt>
    <dd className="dark:text-polar-500 text-base text-gray-500">
      {description}
    </dd>
  </div>
)

const SIGN_COLOR: Record<string, string> = {
  '+': 'text-emerald-500',
  '~': 'text-amber-500',
  '-': 'text-red-500',
}

/** Lines a command printed: a sign in the gutter where the line reports a change. */
export const Output = ({ lines }: { lines: [string, string][] }) => {
  const gutter = lines.some(([sign]) => sign)
  return (
    <div className={`flex flex-col ${gutter ? '' : 'gap-3'}`}>
      {lines.map(([sign, line]) => (
        <div key={line} className="flex gap-3">
          {gutter ? (
            <span className={`w-2 shrink-0 ${SIGN_COLOR[sign] ?? ''}`}>
              {sign}
            </span>
          ) : null}
          <span
            className={`whitespace-pre-wrap ${sign ? 'text-gray-900 dark:text-white' : ''}`}
          >
            {line}
          </span>
        </div>
      ))}
    </div>
  )
}

export const CHANGES: [string, string][] = [
  ['~', 'products.pro'],
  ['', '  price     $29.00 → $39.00'],
  ['', '  benefits  + priority_support'],
  ['+', 'benefits.priority_support'],
]
