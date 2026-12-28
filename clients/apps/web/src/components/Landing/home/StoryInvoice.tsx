import { Text } from '@polar-sh/orbit'
import { twMerge } from 'tailwind-merge'
import { EventGlyph, type EventName } from './EventGlyph'

const LINES: { name: string; amount: string; event?: EventName }[] = [
  { name: 'Pro plan', amount: '$20.00' },
  { name: 'llm.completion', amount: '$188.20', event: 'llm.completion' },
  { name: 'agent.run', amount: '$96.40', event: 'agent.run' },
  { name: 'image.generate', amount: '$52.63', event: 'image.generate' },
  { name: 'tts.generate', amount: '$26.40', event: 'tts.generate' },
]

/** How long the sheet waits for the bars to start moving, and each line for the one above it. */
const ARRIVE = 250
const STAGGER = 90

const Line = ({ name, amount, event }: (typeof LINES)[number]) => (
  <>
    <span className="flex items-center gap-1.5">
      {event && <EventGlyph name={event} />}
      <Text variant="caption" as="span" color="inherit">
        {name}
      </Text>
    </span>
    <Text variant="caption" as="span" color="inherit">
      {amount}
    </Text>
  </>
)

/** The invoice the month adds up to. Its foot is left empty for the bars, which gather there as a barcode. */
export const StoryInvoice = ({ shown }: { shown: boolean }) => {
  const appear = (order: number) => ({
    opacity: shown ? 1 : 0,
    transition: `opacity 400ms ease-out ${shown ? ARRIVE + order * STAGGER : 0}ms`,
  })
  const row =
    'flex items-center justify-between gap-6 motion-reduce:transition-none!'

  return (
    <span
      className="absolute inset-y-0 left-1/2 flex w-full max-w-80 -translate-x-1/2 flex-col justify-between rounded-lg bg-white px-6 pt-5 pb-16 tabular-nums shadow-[0_1px_2px_rgba(17,17,18,0.06),0_12px_32px_-16px_rgba(17,17,18,0.18)] motion-reduce:transition-none! md:pb-20"
      style={appear(0)}
    >
      {LINES.map((line, index) => (
        <span key={line.name} className={row} style={appear(index + 1)}>
          <Line {...line} />
        </span>
      ))}
      <span
        className={twMerge(row, 'border-t border-[#e4e4e4] pt-2')}
        style={appear(LINES.length + 1)}
      >
        <Line name="Total" amount="$383.63" />
      </span>
    </span>
  )
}
