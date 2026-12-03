const W = 1600
const H = 640
const END = 1500
const ETHER = '#6b79ea'

interface Lane {
  name: string
  price: string
  y: number
  /** Where the version is published, and where the next one takes over selling. */
  from: number
  until: number
  /** Where it branches off the version before it. */
  fork?: number
  checkouts: number[]
  after: string
}

const LANES: Lane[] = [
  {
    name: 'V1',
    price: 'PRO $19 A MONTH',
    y: 170,
    from: 120,
    until: 600,
    checkouts: [190, 262, 301, 388, 452, 540],
    after: 'RENEWS AT $19',
  },
  {
    name: 'V2',
    price: 'PRO $29 A MONTH',
    y: 340,
    from: 680,
    until: 1080,
    fork: 600,
    checkouts: [742, 801, 866, 958, 1021],
    after: 'RENEWS AT $29',
  },
  {
    name: 'V3',
    price: 'PRO $39 A MONTH',
    y: 510,
    from: 1160,
    until: END,
    fork: 1080,
    checkouts: [1232, 1318, 1379, 1452],
    after: 'SELLING NOW',
  },
]

interface Layout {
  width: number
  end: number
  fontSize: number
  x: (value: number) => number
  renewalGap: number
}

const WIDE: Layout = {
  width: W,
  end: END,
  fontSize: 20,
  x: (value) => value,
  renewalGap: 94,
}

/** The same graph drawn for a phone: time squeezed to under half, the type set larger against it. */
const NARROW: Layout = {
  width: 700,
  end: 670,
  fontSize: 26,
  x: (value) => 30 + (value - 120) * 0.464,
  renewalGap: 62,
}

const renewals = (from: number, layout: Layout) => {
  const marks: number[] = []
  for (
    let x = from + layout.renewalGap * 0.75;
    x < layout.end - 20;
    x += layout.renewalGap
  )
    marks.push(x)
  return marks
}

const Label = ({
  x,
  y,
  size,
  children,
  dim = false,
  end = false,
  fill = 'currentColor',
}: {
  x: number
  y: number
  size: number
  children: string
  dim?: boolean
  end?: boolean
  fill?: string
}) => (
  <text
    x={x}
    y={y}
    fontSize={size}
    fill={fill}
    opacity={dim ? 0.5 : 1}
    textAnchor={end ? 'end' : 'start'}
    className="font-mono"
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
  const chip = size * 2.5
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
        const start = fork ?? from
        const turn = narrow ? 16 : 28
        const above = index > 0 ? LANES[index - 1].y : lane.y
        const tail = current ? until : until - turn
        return (
          <g key={lane.name}>
            <path
              d={`M${start} 60V${H - 70}`}
              stroke="currentColor"
              strokeOpacity={0.2}
              strokeDasharray="2 8"
            />
            {narrow ? null : (
              <Label x={start + 14} y={74} size={size} dim>
                {`PUBLISH ${lane.name}`}
              </Label>
            )}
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
            {lane.checkouts
              .filter((_, k) => !narrow || k % 2 === 0)
              .map((x) => (
                <rect
                  key={x}
                  x={layout.x(x) - 6}
                  y={lane.y - 6}
                  width={12}
                  height={12}
                  fill={current ? ETHER : 'currentColor'}
                />
              ))}
            {current
              ? null
              : renewals(until, layout).map((x) => (
                  <rect
                    key={x}
                    x={x - 5}
                    y={lane.y - 5}
                    width={10}
                    height={10}
                    className="fill-white stroke-gray-400 dark:fill-[#0a0a0a] dark:stroke-[#8a8a8a]"
                    strokeWidth={2}
                  />
                ))}
            <rect
              x={from}
              y={lane.y - 26 - size * 1.8}
              width={chip}
              height={size * 1.8}
              fill={current ? ETHER : 'currentColor'}
            />
            <text
              x={from + chip / 2}
              y={lane.y - 26 - size * 0.55}
              fontSize={size}
              textAnchor="middle"
              className={`font-mono ${current ? 'fill-black' : 'fill-white dark:fill-black'}`}
            >
              {lane.name}
            </text>
            <Label
              x={from + chip + 16}
              y={lane.y - 26 - size * 0.55}
              size={size}
              dim
            >
              {narrow ? lane.price.slice(4, 7) : lane.price}
            </Label>
            <Label
              x={layout.end}
              y={lane.y + 24 + size}
              size={size}
              end
              dim={!current}
              fill={current ? ETHER : undefined}
            >
              {lane.after}
            </Label>
          </g>
        )
      })}
      <rect
        x={layout.x(120)}
        y={H - 38}
        width={12}
        height={12}
        fill="currentColor"
      />
      <Label x={layout.x(120) + 26} y={H - 26} size={size} dim>
        NEW CHECKOUT
      </Label>
      <rect
        x={layout.x(120) + 27 + size * 9.2}
        y={H - 37}
        width={10}
        height={10}
        fill="none"
        stroke="currentColor"
        strokeOpacity={0.5}
        strokeWidth={2}
      />
      <Label x={layout.x(120) + 52 + size * 9.2} y={H - 26} size={size} dim>
        RENEWAL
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
    <Graph layout={WIDE} className="hidden md:block" />
    <Graph layout={NARROW} className="md:hidden" />
  </>
)
