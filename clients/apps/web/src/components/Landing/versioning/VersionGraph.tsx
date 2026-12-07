const W = 1600
const H = 600
const END = 1500

interface Lane {
  name: string
  short: string
  price: number
  y: number
  /** Where the version is published, and where the next one takes over selling. */
  from: number
  until: number
  /** Where it branches off the version before it. */
  fork?: number
  after: string
}

const LANES: Lane[] = [
  {
    name: 'Version 1',
    short: 'V1',
    price: 19,
    y: 110,
    from: 120,
    until: 600,
    after: 'Renews at $19',
  },
  {
    name: 'Version 2',
    short: 'V2',
    price: 29,
    y: 280,
    from: 680,
    until: 1080,
    fork: 600,
    after: 'Renews at $29',
  },
  {
    name: 'Version 3',
    short: 'V3',
    price: 39,
    y: 450,
    from: 1160,
    until: END,
    fork: 1080,
    after: 'Selling now',
  },
]

interface Layout {
  width: number
  end: number
  fontSize: number
  x: (value: number) => number
  /** How far apart the marks on a line sit, in the graph's own time. */
  step: number
}

const WIDE: Layout = {
  width: W,
  end: END,
  fontSize: 20,
  x: (value) => value,
  step: 94,
}

/** The same graph drawn for a phone: time squeezed to under half, the type set larger against it. */
const NARROW: Layout = {
  width: 700,
  end: 670,
  fontSize: 26,
  x: (value) => 30 + (value - 120) * 0.464,
  step: 188,
}

/** Evenly spaced marks along a version's line: checkouts while it sells, renewals once the next one has taken over. */
const marks = (lane: Lane, layout: Layout) => {
  const all: number[] = []
  for (let x = lane.from + 70; x < END - 20; x += layout.step) all.push(x)
  return {
    checkouts: all.filter((x) => x < lane.until - 30),
    renewals: all.filter((x) => x > lane.until + 30),
  }
}

const Label = ({
  x,
  y,
  size,
  children,
  dim = false,
  end = false,
}: {
  x: number
  y: number
  size: number
  children: string
  dim?: boolean
  end?: boolean
}) => (
  <text
    x={x}
    y={y}
    fontSize={size}
    fill="currentColor"
    opacity={dim ? 0.5 : 1}
    textAnchor={end ? 'end' : 'start'}
    className="font-sans"
  >
    {children}
  </text>
)

const Graph = ({
  layout,
  className,
}: {
  layout: Layout
  className: string
}) => {
  const narrow = layout !== WIDE
  const size = layout.fontSize
  const legend = layout.x(120)
  return (
    <svg
      viewBox={`0 0 ${layout.width} ${H}`}
      role="img"
      aria-label="Three versions of a catalog over time. Each one takes new checkouts until the next is published, and its customers keep renewing at the price they bought."
      className={`h-auto w-full text-gray-900 dark:text-white ${className}`}
    >
      {LANES.map((lane, index) => {
        const current = lane.until === END
        const from = layout.x(lane.from)
        const until = layout.x(lane.until)
        const fork = lane.fork ? layout.x(lane.fork) : undefined
        const turn = narrow ? 16 : 28
        const above = index > 0 ? LANES[index - 1].y : lane.y
        const tail = current ? until : until - turn
        const { checkouts, renewals } = marks(lane, layout)
        return (
          <g key={lane.name}>
            {fork ? (
              <path
                d={`M${fork - turn} ${above}A${turn} ${turn} 0 0 1 ${fork} ${above + turn}V${lane.y - turn}A${turn} ${turn} 0 0 0 ${fork + turn} ${lane.y}H${from}`}
                stroke="currentColor"
                strokeWidth={2}
                fill="none"
              />
            ) : null}
            <path
              d={`M${from} ${lane.y}H${tail}`}
              stroke="currentColor"
              strokeWidth={2}
            />
            {current ? null : (
              <path
                d={`M${tail} ${lane.y}H${layout.end}`}
                stroke="currentColor"
                strokeOpacity={0.35}
                strokeWidth={2}
              />
            )}
            {checkouts.map((x) => (
              <circle
                key={x}
                cx={layout.x(x)}
                cy={lane.y}
                r={6}
                fill="currentColor"
              />
            ))}
            {current
              ? null
              : renewals.map((x) => (
                  <circle
                    key={x}
                    cx={layout.x(x)}
                    cy={lane.y}
                    r={5}
                    className="fill-white stroke-gray-400 dark:fill-[#0a0a0a] dark:stroke-[#8a8a8a]"
                    strokeWidth={2}
                  />
                ))}
            <Label x={from} y={lane.y - 24} size={size}>
              {narrow ? lane.short : lane.name}
            </Label>
            <Label
              x={from + size * (narrow ? 1.9 : 4.9)}
              y={lane.y - 24}
              size={size}
              dim
            >
              {narrow ? `$${lane.price}` : `$${lane.price} a month`}
            </Label>
            <Label
              x={layout.end}
              y={lane.y + 20 + size}
              size={size}
              end
              dim={!current}
            >
              {lane.after}
            </Label>
          </g>
        )
      })}
      <circle cx={legend + 6} cy={H - 32} r={6} fill="currentColor" />
      <Label x={legend + 24} y={H - 25} size={size} dim>
        New checkout
      </Label>
      <circle
        cx={legend + 30 + size * 7.6}
        cy={H - 32}
        r={5}
        fill="none"
        stroke="currentColor"
        strokeOpacity={0.5}
        strokeWidth={2}
      />
      <Label x={legend + 47 + size * 7.6} y={H - 25} size={size} dim>
        Renewal
      </Label>
    </svg>
  )
}

/**
 * Three versions as branches of one catalog. A version sells from the moment it is published until the next
 * one is, and its line runs on after that: the customers who bought it keep renewing on it.
 */
export const VersionGraph = () => (
  <>
    <Graph layout={WIDE} className="hidden lg:block" />
    <Graph layout={NARROW} className="lg:hidden" />
  </>
)
