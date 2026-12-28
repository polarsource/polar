export type EventName =
  | 'llm.completion'
  | 'agent.run'
  | 'tts.generate'
  | 'image.generate'
  | 'code.execute'
  | 'web.search'

/** Lines of a reply, written one after another. */
const LINES = ['100%', '100%', '60%']

const Completion = () => (
  <span className="flex w-2.5 flex-col gap-[2px]">
    {LINES.map((width, index) => (
      <span
        key={index}
        className="h-[1.5px] origin-left animate-[write-line_2.8s_ease-out_infinite_both] rounded-full bg-current motion-reduce:animate-none"
        style={{ width, animationDelay: `${index * 350}ms` }}
      />
    ))}
  </span>
)

const Run = () => (
  <svg
    viewBox="0 0 12 12"
    fill="none"
    stroke="currentColor"
    strokeWidth={1.5}
    className="size-2.5 animate-spin motion-reduce:animate-none"
  >
    <circle cx={6} cy={6} r={5} opacity={0.2} />
    <path d="M6 1a5 5 0 0 1 5 5" strokeLinecap="round" />
  </svg>
)

/** Each bar's height, and a pace of its own so they never move together. */
const BARS = [
  { height: '50%', ms: 620 },
  { height: '100%', ms: 780 },
  { height: '70%', ms: 540 },
  { height: '90%', ms: 700 },
]

const Speech = () => (
  <span className="flex h-2.5 w-2.5 items-center justify-between">
    {BARS.map(({ height, ms }) => (
      <span
        key={ms}
        className="w-[1.5px] animate-[speak_ease-in-out_infinite_alternate] rounded-full bg-current motion-reduce:animate-none"
        style={{ height, animationDuration: `${ms}ms` }}
      />
    ))}
  </span>
)

/** When each pixel of the picture comes in, in no apparent order. */
const PIXELS = [0, 700, 300, 900, 500, 1100, 200, 1000, 600]

const Picture = () => (
  <span className="grid size-2.5 grid-cols-3 gap-px">
    {PIXELS.map((delay) => (
      <span
        key={delay}
        className="animate-[develop_1.2s_ease-in-out_infinite_alternate_both] rounded-[0.5px] bg-current motion-reduce:animate-none"
        style={{ animationDelay: `${delay}ms` }}
      />
    ))}
  </span>
)

const STROKE = {
  viewBox: '0 0 12 12',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.5,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
} as const

const Prompt = () => (
  <svg {...STROKE} className="size-2.5">
    <path d="M1.5 2.5 5 6 1.5 9.5" />
    <path
      d="M7 9.5h4"
      className="animate-[blink_1s_linear_infinite] motion-reduce:animate-none"
    />
  </svg>
)

const Search = () => (
  <svg
    {...STROKE}
    className="size-2.5 animate-[look-around_2.4s_ease-in-out_infinite] motion-reduce:animate-none"
  >
    <circle cx={5} cy={5} r={3.75} />
    <path d="m8 8 3 3" />
  </svg>
)

const GLYPHS = {
  'llm.completion': Completion,
  'agent.run': Run,
  'tts.generate': Speech,
  'image.generate': Picture,
  'code.execute': Prompt,
  'web.search': Search,
}

const COLORS: Record<EventName, string> = {
  'llm.completion': '#4f74f9',
  'agent.run': '#ee7d3b',
  'tts.generate': '#22a578',
  'image.generate': '#9a6bf0',
  'code.execute': '#1d9fb8',
  'web.search': '#e0569b',
}

/** What an event is doing, in miniature: a reply being written, a run in progress, a voice speaking, and so on. */
export const EventGlyph = ({ name }: { name: EventName }) => {
  const Glyph = GLYPHS[name]
  return (
    <span
      aria-hidden
      className="flex size-2.5 items-center justify-center"
      style={{ color: COLORS[name] }}
    >
      <Glyph />
    </span>
  )
}
