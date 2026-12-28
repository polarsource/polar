import { Text } from '@polar-sh/orbit'
import { EventGlyph, type EventName } from './EventGlyph'
import { StoryInvoice } from './StoryInvoice'

const COUNT = 64
/** The cost's share of revenue over the month, in percent. */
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
    /** Its place and thickness in the barcode on the invoice, which is as wide as the lines above it. */
    code: `calc(50% + (min(100%, 20rem) - 3rem) * ${(along - 0.5).toFixed(4)})`,
    thickness: `${[1, 2, 1, 1, 3, 1, 2][(index * 5) % 7]}px`,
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

/** A few of the events, named. Each sits where its chip covers no other dot halfway. */
const NAMES: Record<number, EventName> = {
  8: 'llm.completion',
  19: 'image.generate',
  28: 'agent.run',
  40: 'code.execute',
  44: 'tts.generate',
  53: 'web.search',
}

/** The names there is no room for on a phone. */
const CROWDED = [28, 40, 53]

/** Where a mark sits at each step: an event, its metered share, a bar of the invoice's code, then the part kept. */
const shape = (
  step: number,
  { drift, share, cost, thickness }: (typeof MARKS)[number],
) =>
  [
    { bottom: `${drift}%`, height: '3px', width: '3px' },
    { bottom: '0%', height: `${share}%`, width: '1px' },
    { bottom: '20px', height: '32px', width: thickness },
    {
      bottom: `calc(${cost}% + ${HALF_GAP})`,
      height: `calc(${100 - cost}% - ${HALF_GAP})`,
      width: '1px',
    },
  ][step]

/** The dot of a named event, larger than the rest and with a halo. */
const namedDot = (drift: number) => ({
  bottom: `calc(${drift}% - 2px)`,
  height: '7px',
  width: '7px',
  boxShadow: '0 0 0 4px rgba(17,17,18,0.1)',
})

const PLACE = 'absolute -translate-x-1/2 rounded-full'
/** Hidden marks move at once and only fade, so the next round can start from the dots unseen. */
const move = (hidden: boolean, delay: number) =>
  hidden
    ? { transition: 'opacity 400ms ease-in-out' }
    : {
        transition: `bottom 700ms ease-in-out ${delay}ms, height 700ms ease-in-out ${delay}ms, width 700ms ease-in-out ${delay}ms, box-shadow 700ms ease-in-out ${delay}ms, opacity 400ms ease-out ${delay}ms`,
      }

/** The name of an event on a stem that rises from its dot. The chip is set so the stem meets the middle of its glyph. */
const Tag = ({
  name,
  drift,
  crowded,
  shown,
  delay,
}: {
  name: EventName
  drift: number
  crowded: boolean
  shown: boolean
  delay: number
}) => (
  <span
    className={`absolute z-10 ${crowded ? 'max-md:hidden' : ''}`}
    style={{
      bottom: `calc(${drift}% + 5px)`,
      transition: `opacity 400ms ease-out ${shown ? delay + 150 : 0}ms`,
      opacity: shown ? 1 : 0,
    }}
  >
    <span className="absolute bottom-0 h-5 w-px -translate-x-1/2 bg-[#c4c4c4]" />
    <span className="absolute bottom-5 -left-[15px] flex items-center gap-1.5 rounded-full bg-white px-2.5 py-1 whitespace-nowrap shadow-[0_1px_2px_rgba(17,17,18,0.06)]">
      <EventGlyph name={name} />
      <Text variant="caption" as="span" color="inherit">
        {name}
      </Text>
    </span>
  </span>
)

/** The same marks through all four steps, so one drawing turns into the next. The dots come in one by one. */
export const Marks = ({ step, hidden }: { step: number; hidden: boolean }) => (
  <>
    <StoryInvoice shown={step === 2 && !hidden} />
    {MARKS.map((mark, index) => {
      const delay = index * (step === 0 ? 22 : 8)
      const name = NAMES[index]
      return (
        <span
          key={index}
          className="absolute inset-y-0 w-0 motion-reduce:transition-none! motion-reduce:*:transition-none!"
          style={{
            left: step === 2 ? mark.code : mark.left,
            transition: hidden
              ? undefined
              : `left 700ms ease-in-out ${delay}ms`,
          }}
        >
          <span
            className={`${PLACE} bg-[#111112]`}
            style={{
              ...shape(step, mark),
              ...(name && step === 0 && namedDot(mark.drift)),
              ...move(hidden, delay),
              opacity: hidden ? 0 : 1,
            }}
          />
          {name && (
            <Tag
              name={name}
              drift={mark.drift}
              crowded={CROWDED.includes(index)}
              shown={step === 0 && !hidden}
              delay={delay}
            />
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
