import type { PropsWithChildren } from 'react'

interface DisplayTitleProps {
  /** Any CSS font size, usually a `clamp()` fitted to the length of the line. */
  size: string
  /** The page's own title by default; another element for large type further down. */
  as?: 'h1' | 'h2' | 'h3' | 'p'
}

/** An oversized headline, larger than Orbit's heading scale goes. */
export const DisplayTitle = ({
  size,
  as: Tag = 'h1',
  children,
}: PropsWithChildren<DisplayTitleProps>) => (
  <Tag
    className="font-display text-balance"
    style={{
      fontSize: size,
      fontWeight: 430,
      lineHeight: Tag === 'h2' ? 1.15 : 1,
      // Larger type looks looser, so the page's own title is set tighter.
      letterSpacing: Tag === 'h1' ? '-0.025em' : '-0.015em',
    }}
  >
    {children}
  </Tag>
)
