const GLYPHS = {
  /** One more. */
  signUp: {
    circles: [[18, 18, 10]],
    path: 'M18 2v32M13.5 18h9',
  },
  /** Two things joined. */
  build: {
    circles: [
      [12, 18, 10],
      [24, 18, 10],
    ],
    path: 'M2 18h32',
  },
  /** A dial, its hand turned against the line. */
  operate: {
    circles: [[18, 18, 10]],
    path: 'M6.7 29.3l7.1-7.1M22.2 13.8l7.1-7.1M14.8 14.8l6.4 6.4',
  },
  /** Something passing from one side to the other. */
  buy: {
    circles: [[18, 18, 10]],
    path: 'M2 18h6M28 18h6M13.5 18h9',
  },
}

export type AgentGlyphName = keyof typeof GLYPHS

/** What an agent does, drawn as circles and lines. */
export const AgentGlyph = ({ name }: { name: AgentGlyphName }) => {
  const { circles, path } = GLYPHS[name]
  return (
    <svg
      aria-hidden
      width={36}
      height={36}
      viewBox="0 0 36 36"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.25}
    >
      {circles.map(([cx, cy, r]) => (
        <circle key={cx} cx={cx} cy={cy} r={r} />
      ))}
      <path d={path} />
    </svg>
  )
}
