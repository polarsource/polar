import { DOTS, FOG, GROUND, MIST, poster, SNOW } from './FeatureMarks'

/** Three drawings for what the merchant of record covers, in the same hand as the feature marks. */

const L = 22
const R = 98

/** Where the price ends and the tax begins, for three customers in three places. */
const RATES: [number, number][] = [
  [42, 76],
  [60, 64],
  [78, 84],
]

/**
 * The right tax everywhere: three sales side by side, each one the price in Snow and the tax carried on from it in
 * Mist. The tax starts at a different point on every line.
 */
export const TaxEverywhereMark = poster(
  <>
    <line x1={L} y1={36} x2={L} y2={84} stroke={FOG} {...DOTS} />
    {RATES.map(([y, split]) => (
      <g key={y}>
        <line x1={L} y1={y} x2={split} y2={y} stroke={SNOW} />
        <line x1={split} y1={y} x2={R} y2={y} stroke={MIST} {...DOTS} />
        <path d={`M${R} ${y - 4}v8`} stroke={MIST} />
        <circle cx={L} cy={y} r={2.5} stroke={SNOW} fill={GROUND} />
        <circle cx={split} cy={y} r={3} stroke={SNOW} fill={GROUND} />
      </g>
    ))}
  </>,
  'Three sales, each with its tax starting at a different point',
)

const FORK = 46

/**
 * Registered and remitted: the tax collected comes in on one line and forks to three authorities, each paid, filled,
 * at the end.
 */
export const RemittedMark = poster(
  <>
    <path
      d={`M${FORK} 60C${FORK + 14} 60 ${FORK + 10} 38 ${FORK + 26} 38H${R - 2}`}
      stroke={MIST}
    />
    <path
      d={`M${FORK} 60C${FORK + 14} 60 ${FORK + 10} 82 ${FORK + 26} 82H${R - 2}`}
      stroke={MIST}
    />
    <line x1={L} y1={60} x2={R - 2} y2={60} stroke={SNOW} />
    <circle cx={L} cy={60} r={2.5} stroke={SNOW} fill={GROUND} />
    <circle cx={FORK} cy={60} r={3} stroke={SNOW} fill={GROUND} />
    {[38, 60, 82].map((y) => (
      <rect key={y} x={R - 3} y={y - 3} width={6} height={6} fill={SNOW} />
    ))}
  </>,
  'Collected tax forking to three authorities, each one paid',
)

const BACK = 38
const TURN = 78
const ORDER = 50
const REACH = (TURN - BACK) / 2
const LOW = ORDER + REACH

/**
 * Invoices, refunds and disputes: an order running to its invoice, filled, at the end, and a refund swinging back
 * under it in Mist to an earlier point on the same line.
 */
export const InvoiceMark = poster(
  <>
    <line x1={L} y1={ORDER} x2={R} y2={ORDER} stroke={SNOW} />
    <path
      d={`M${TURN} ${ORDER}A${REACH} ${REACH} 0 0 1 ${BACK} ${ORDER}`}
      stroke={MIST}
    />
    <path d={`M61.5 ${LOW - 3.5}L57 ${LOW}L61.5 ${LOW + 3.5}`} stroke={MIST} />
    <circle cx={L} cy={ORDER} r={2.5} stroke={SNOW} fill={GROUND} />
    <circle cx={BACK} cy={ORDER} r={2.5} stroke={MIST} fill={GROUND} />
    <circle cx={TURN} cy={ORDER} r={3} stroke={SNOW} fill={GROUND} />
    <rect x={R - 3} y={ORDER - 3} width={6} height={6} fill={SNOW} />
  </>,
  'An order running to its invoice, with a refund swinging back under it',
)
