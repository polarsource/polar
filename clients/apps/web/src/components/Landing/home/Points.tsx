import { Text } from '@polar-sh/orbit'
import { PROSE } from './ground'

export interface Point {
  name: string
  body: string
}

const COLUMNS = {
  2: 'md:grid-cols-2',
  3: 'md:grid-cols-3',
  4: 'md:grid-cols-4',
}

/** Short facts set in columns under a figure. */
export const Points = ({
  points,
  columns,
}: {
  points: Point[]
  columns: keyof typeof COLUMNS
}) => (
  <ul
    className={`grid gap-x-3 gap-y-8 pt-8 max-md:grid-cols-1 ${COLUMNS[columns]}`}
  >
    {points.map(({ name, body }) => (
      <li
        key={name}
        className={`flex flex-col gap-1 border-l-2 border-[#e4e4e4] pl-4 md:pr-6 [&>h3:is(h3)]:font-medium! ${PROSE}`}
      >
        <Text variant="body" as="h3" color="inherit">
          {name}
        </Text>
        <Text variant="body" as="p" color="muted" wrap="pretty">
          {body}
        </Text>
      </li>
    ))}
  </ul>
)
