import { Text } from '@polar-sh/orbit'

const COUNT = 64
/** The plan's share of the invoice and the cost's share of revenue over the month, in percent. */
const PLAN = 5
const COST = 32
const HALF_GAP = '7px'

/** One mark for each slice of the month: where its event sits, and how much it counted for. */
const MARKS = Array.from({ length: COUNT }, (_, index) => {
  const along = index / (COUNT - 1)
  const climb = 0.1 + 0.9 * along ** 1.5
  return {
    left: `${(along * 100).toFixed(2)}%`,
    drift: Math.round(50 + 42 * Math.sin(index * 1.9) * Math.cos(index * 0.7)),
    share: Math.round(
      Math.min(1, climb * (0.84 + 0.16 * Math.sin(index * 2.4))) * 100,
    ),
    plan: along * 100 < PLAN,
    /** The cost's share at this point of the month: it moves around the month's figure and ends lower than it began. */
    cost: Math.round(
      COST +
        9 -
        18 * along +
        7 * Math.sin(index * 0.42) +
        3 * Math.sin(index * 1.7),
    ),
  }
})

/** A few of the events, named. */
const NAMES: Record<number, string> = {
  8: 'llm.completion',
  29: 'agent.run',
  51: 'tts.generate',
}

/** The name in the middle, which has no room on a phone. */
const CROWDED = 29

/** Where a mark sits at each step: an event, its metered share, the full charge, then the part kept. */
const shape = (step: number, { drift, share, cost }: (typeof MARKS)[number]) =>
  [
    { bottom: `${drift}%`, height: '3px', width: '3px' },
    { bottom: '0%', height: `${share}%`, width: '1px' },
    { bottom: '0%', height: '100%', width: '1px' },
    {
      bottom: `calc(${cost}% + ${HALF_GAP})`,
      height: `calc(${100 - cost}% - ${HALF_GAP})`,
      width: '1px',
    },
  ][step]

const PLACE = 'absolute -translate-x-1/2 rounded-full'
/** Hidden marks move at once and only fade, so the next round can start from the dots unseen. */
const move = (hidden: boolean, delay: number) =>
  hidden
    ? { transition: 'opacity 400ms ease-in-out' }
    : {
        transition: `bottom 700ms ease-in-out ${delay}ms, height 700ms ease-in-out ${delay}ms, width 700ms ease-in-out ${delay}ms, background-color 700ms ease-in-out ${delay}ms, opacity 400ms ease-out ${delay}ms`,
      }

/** The same marks through all four steps, so one drawing turns into the next. The dots come in one by one. */
export const Marks = ({ step, hidden }: { step: number; hidden: boolean }) => (
  <>
    {MARKS.map((mark, index) => {
      const delay = index * (step === 0 ? 22 : 8)
      return (
        <span
          key={index}
          className="absolute inset-y-0 w-0 motion-reduce:*:transition-none!"
          style={{ left: mark.left }}
        >
          <span
            className={`${PLACE} ${step === 2 && mark.plan ? 'bg-[#a8a8a8]' : 'bg-[#111112]'}`}
            style={{
              ...shape(step, mark),
              ...move(hidden, delay),
              opacity: hidden ? 0 : 1,
            }}
          />
          {NAMES[index] && (
            <span
              className={`absolute z-10 rounded-full bg-white px-2.5 py-1 whitespace-nowrap shadow-[0_1px_2px_rgba(17,17,18,0.06)] ${index > COUNT / 2 ? 'right-2' : 'left-2'} ${index === CROWDED ? 'max-sm:hidden' : ''}`}
              style={{
                bottom: `calc(${mark.drift}% + 6px)`,
                transition: `opacity 400ms ease-out ${hidden || step !== 0 ? 0 : delay + 150}ms`,
                opacity: step === 0 && !hidden ? 1 : 0,
              }}
            >
              <Text variant="caption" as="span" color="inherit">
                {NAMES[index]}
              </Text>
            </span>
          )}
          <span
            className={`${PLACE} bottom-0 w-px bg-[#a8a8a8]`}
            style={{
              height: `calc(${mark.cost}% - ${HALF_GAP})`,
              ...move(hidden, delay),
              opacity: step === 3 && !hidden ? 1 : 0,
            }}
          />
        </span>
      )
    })}
  </>
)
