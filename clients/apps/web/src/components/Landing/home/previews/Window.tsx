import { Text } from '@polar-sh/orbit'
import type { PropsWithChildren, ReactNode } from 'react'
import { twMerge } from 'tailwind-merge'

/** A piece of the product, running off the top and the right of the card it sits in. It only illustrates, so it stays out of the reading order. */
export const Window = ({
  className,
  children,
}: PropsWithChildren<{ className?: string }>) => (
  <div
    aria-hidden
    className={twMerge(
      'relative -mt-px -mr-px flex grow overflow-hidden rounded-bl-xl bg-[#fafafa] text-[#111112]',
      className,
    )}
  >
    {children}
  </div>
)

export const Label = ({
  muted = false,
  children,
}: PropsWithChildren<{ muted?: boolean }>) => (
  <span
    className={twMerge(
      'whitespace-nowrap tabular-nums',
      muted && 'text-[#6b6c6e]',
    )}
  >
    <Text variant="default" as="span" color="inherit">
      {children}
    </Text>
  </span>
)

/** One line of a list or a bill: what it is, and what it comes to. */
export const Row = ({
  name,
  value,
  muted = false,
  className,
}: {
  name: ReactNode
  value: ReactNode
  muted?: boolean
  className?: string
}) => (
  <div
    className={twMerge(
      'flex items-center justify-between gap-6 border-t border-[#ececec] py-3',
      className,
    )}
  >
    <Label muted={muted}>{name}</Label>
    <Label muted={muted}>{value}</Label>
  </div>
)

export const Headline = ({
  name,
  value,
}: {
  name: string
  value: ReactNode
}) => (
  <div className="flex flex-col gap-1">
    <Label muted>{name}</Label>
    <span className="whitespace-nowrap tabular-nums">
      <Text variant="heading-xs" as="span" color="inherit">
        {value}
      </Text>
    </span>
  </div>
)

/** A control as the product draws it. */
export const Control = ({
  tone = 'outline',
  className,
  children,
}: PropsWithChildren<{
  tone?: 'solid' | 'outline' | 'selected'
  className?: string
}>) => (
  <div
    className={twMerge(
      'flex h-10 items-center justify-center rounded-lg border px-4',
      tone === 'solid' &&
        'rounded-full border-[#111112] bg-[#111112] text-white',
      tone === 'outline' && 'border-[#ececec] bg-white',
      tone === 'selected' && 'border-[#111112] bg-white',
      className,
    )}
  >
    <Label>{children}</Label>
  </div>
)

const DOT = { green: 'bg-[#3f9d63]', blue: 'bg-[#4c7dff]' }

/** Where something stands: a small dot of colour and the word, in ink. */
export const State = ({
  color = 'green',
  children,
}: PropsWithChildren<{ color?: keyof typeof DOT }>) => (
  <span className="inline-flex items-center gap-2 whitespace-nowrap">
    <span className={twMerge('size-1.5 rounded-full', DOT[color])} />
    <Text variant="default" as="span" color="inherit">
      {children}
    </Text>
  </span>
)
