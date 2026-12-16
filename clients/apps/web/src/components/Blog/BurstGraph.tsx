import { Text } from '@polar-sh/orbit'
import { Figure } from './Figure'

const START = 14
const ZERO = 50
const EMPTY_AT = 50
const NOTICED_AT = 80
const OVERSPENT = ZERO + ((ZERO - START) / EMPTY_AT) * (NOTICED_AT - EMPTY_AT)

/** Credits running out during a burst: with Polar they stop at zero, without it usage carries on until a late balance arrives. */
export const BurstGraph = () => (
  <Figure
    title="Credits hit zero during a burst"
    subtitle="Illustration, not measured data"
    caption="The shaded area is usage you pay the model provider for after credits hit zero."
  >
    <div className="relative h-56">
      <svg
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
        role="img"
        aria-label="Credits fall to zero. With Polar they stay there. Without real-time usage they keep falling below zero before access stops."
        fill="none"
        stroke="currentColor"
        className="absolute inset-0 h-full w-full text-black dark:text-white [&_*]:[vector-effect:non-scaling-stroke]"
      >
        <path
          d={`M${EMPTY_AT} ${ZERO}L${NOTICED_AT} ${OVERSPENT}H100V${ZERO}Z`}
          fill="currentColor"
          fillOpacity={0.08}
          stroke="none"
        />
        <path d={`M0 ${ZERO}H${EMPTY_AT}`} strokeOpacity={0.2} />
        <path
          d={`M${EMPTY_AT} ${ZERO}L${NOTICED_AT} ${OVERSPENT}H100`}
          strokeOpacity={0.5}
          strokeWidth={2}
          strokeDasharray="4 4"
        />
        <path d={`M0 ${START}L${EMPTY_AT} ${ZERO}H100`} strokeWidth={2} />
      </svg>
      <div className="absolute top-0 left-0">
        <Text variant="caption" color="muted" as="p">
          Credits
        </Text>
      </div>
      <div className="absolute left-0 pt-2" style={{ top: `${ZERO}%` }}>
        <Text variant="caption" color="muted" as="p">
          Zero
        </Text>
      </div>
      <div
        className="absolute right-0 pb-2"
        style={{ bottom: `${100 - ZERO}%` }}
      >
        <Text variant="caption" as="p">
          With Polar
        </Text>
      </div>
      <div className="absolute right-0 pt-2" style={{ top: `${OVERSPENT}%` }}>
        <Text variant="caption" color="muted" as="p">
          Without real-time usage
        </Text>
      </div>
      <div className="absolute bottom-0 left-0">
        <Text variant="caption" color="muted" as="p">
          Time →
        </Text>
      </div>
    </div>
  </Figure>
)
