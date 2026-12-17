const SIZE = 120
const RADIUS = 28
/** From the middle of one circle to the middle of the next, so every pair overlaps alike. */
const SPACING = 40

const round = (value: number) => Math.round(value * 100) / 100

/** The same circle, as many times as asked for, in a ring. */
export const PlanGlyph = ({ circles }: { circles: number }) => {
  const reach = circles > 1 ? SPACING / (2 * Math.sin(Math.PI / circles)) : 0
  const start = circles === 2 ? 0 : -Math.PI / 2

  return (
    <svg
      aria-hidden
      viewBox={`0 0 ${SIZE} ${SIZE}`}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.25}
      className="size-30 md:size-40"
    >
      {Array.from({ length: circles }, (_, index) => {
        const angle = start + (index * 2 * Math.PI) / circles
        return (
          <circle
            key={index}
            cx={round(SIZE / 2 + Math.cos(angle) * reach)}
            cy={round(SIZE / 2 + Math.sin(angle) * reach)}
            r={RADIUS}
          />
        )
      })}
    </svg>
  )
}
