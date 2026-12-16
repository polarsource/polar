import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import type { PropsWithChildren } from 'react'

interface FigureProps {
  title: string
  subtitle?: string
  caption?: string
  /** Lets the panel run as wide as the cover image. The text stays in the article column. */
  wide?: boolean
}

/** A graphic in an article: its title, the drawing in a panel, and a closing line. */
export const Figure = ({
  title,
  subtitle,
  caption,
  wide = false,
  children,
}: PropsWithChildren<FigureProps>) => (
  <figure className="not-prose my-12">
    <Box flexDirection="column" rowGap="2xl">
      <Box flexDirection="column" rowGap="xs">
        <Text variant="heading-xxs" as="h4">
          {title}
        </Text>
        {subtitle ? (
          <Text variant="body" color="muted" as="p">
            {subtitle}
          </Text>
        ) : null}
      </Box>
      <div
        className={`dark:bg-polar-900 rounded-2xl bg-gray-50 p-6 ${wide ? 'lg:-mx-32 lg:p-12' : 'md:p-8'}`}
      >
        {children}
      </div>
      {caption ? (
        <Text variant="body" color="muted" as="p">
          {caption}
        </Text>
      ) : null}
    </Box>
  </figure>
)
