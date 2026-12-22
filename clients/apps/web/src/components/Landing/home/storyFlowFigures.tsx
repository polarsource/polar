import { twMerge } from 'tailwind-merge'

const MOVE = 'transition-[scale,opacity,width] motion-reduce:transition-none'

/** Events as they come in: small marks at uneven heights. */
const EVENTS = Array.from({ length: 36 }, (_, index) => ({
  left: ((index / 35) * 100).toFixed(2),
  top: (50 + 44 * Math.sin(index * 1.9) * Math.cos(index * 0.7)).toFixed(2),
}))

export const Events = ({ on }: { on: boolean }) => (
  <>
    {EVENTS.map(({ left, top }, index) => (
      <span
        key={index}
        className={twMerge(
          MOVE,
          'absolute size-[3px] rounded-full bg-[#111112] duration-300',
          on ? 'opacity-100' : 'opacity-0',
        )}
        style={{
          left: `${left}%`,
          top: `${top}%`,
          transitionDelay: on ? `${index * 35}ms` : '0ms',
        }}
      />
    ))}
  </>
)

/** The same events, counted: a share of the tallest bar each. */
const BARS = Array.from({ length: 36 }, (_, index) => {
  const climb = 0.12 + 0.88 * (index / 35) ** 1.4
  const share = Math.min(1, climb * (0.86 + 0.14 * Math.sin(index * 2.4)))
  return Math.round(share * 100)
})

export const Bars = ({ on }: { on: boolean }) => (
  <span className="absolute inset-0 flex items-end justify-between">
    {BARS.map((share, index) => (
      <span
        key={index}
        className={twMerge(
          MOVE,
          'w-px origin-bottom bg-[#111112] duration-500',
          on ? 'scale-y-100' : 'scale-y-0',
        )}
        style={{
          height: `${share}%`,
          transitionDelay: on ? `${index * 25}ms` : '0ms',
        }}
      />
    ))}
  </span>
)

/** The charge: one line drawn across. */
export const Charge = ({ on }: { on: boolean }) => (
  <span
    className={twMerge(
      MOVE,
      'absolute bottom-0 left-0 h-px bg-[#111112] duration-1000 ease-out',
    )}
    style={{ width: on ? '100%' : '0%' }}
  />
)

/** What was kept: revenue above, cost below at its share of it, and the distance between them measured. */
export const Gap = ({ on, share }: { on: boolean; share: number }) => (
  <>
    <span
      className={twMerge(
        MOVE,
        'absolute top-0 left-0 h-px bg-[#111112] duration-700 ease-out',
      )}
      style={{ width: on ? '100%' : '0%' }}
    />
    <span
      className={twMerge(
        MOVE,
        'absolute left-0 h-px bg-[#a8a8a8] duration-700 ease-out',
      )}
      style={{
        top: `${share}%`,
        width: on ? '100%' : '0%',
        transitionDelay: on ? '250ms' : '0ms',
      }}
    />
    <span
      className={twMerge(
        MOVE,
        'absolute top-0 right-0 w-px origin-top bg-[#111112] duration-500 ease-out',
        on ? 'scale-y-100' : 'scale-y-0',
      )}
      style={{ height: `${share}%`, transitionDelay: on ? '700ms' : '0ms' }}
    />
  </>
)
