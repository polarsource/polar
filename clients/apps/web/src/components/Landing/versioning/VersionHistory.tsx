interface Line {
  item: string
  field: string
  before?: string
  after: string
}

const HISTORY: {
  name: string
  date: string
  current?: boolean
  lines: Line[]
}[] = [
  {
    name: 'Version 3',
    date: 'Mar 9',
    current: true,
    lines: [
      { item: 'Pro', field: 'Price', before: '$29.00', after: '$39.00' },
      { item: 'Pro', field: 'Benefits', after: 'Priority support' },
      { item: 'Priority support', field: 'Benefit', after: 'Added' },
    ],
  },
  {
    name: 'Version 2',
    date: 'Feb 3',
    lines: [
      { item: 'Pro', field: 'Price', before: '$19.00', after: '$29.00' },
      {
        item: 'Pro',
        field: 'Billing',
        before: 'Monthly',
        after: 'Monthly, yearly',
      },
    ],
  },
  {
    name: 'Version 1',
    date: 'Jan 12',
    lines: [{ item: 'Pro', field: 'Product', after: 'Added' }],
  },
]

/** The catalog's history, newest first: every version with the fields it changed, old value beside new. */
export const VersionHistory = () => (
  <ol className="dark:border-polar-800 flex w-full flex-col border-t border-gray-200">
    {HISTORY.map((version) => (
      <li
        key={version.name}
        className="dark:border-polar-800 flex flex-col gap-3 border-b border-gray-200 py-6"
      >
        <div className="flex items-baseline justify-between gap-4">
          <span className="flex items-baseline gap-3">
            <span>{version.name}</span>
            {version.current ? (
              <span className="dark:text-polar-500 text-gray-500">Current</span>
            ) : null}
          </span>
          <span className="dark:text-polar-500 text-gray-500 tabular-nums">
            {version.date}
          </span>
        </div>
        <dl className="dark:text-polar-500 flex flex-col gap-1.5 text-gray-500">
          {version.lines.map((line) => (
            <div
              key={`${line.item}-${line.field}`}
              className="grid grid-cols-[minmax(0,2fr)_minmax(0,1.5fr)_minmax(0,3fr)] gap-4"
            >
              <dt className="truncate">{line.item}</dt>
              <dd className="truncate">{line.field}</dd>
              <dd className="flex min-w-0 gap-2">
                {line.before ? (
                  <span className="truncate line-through">{line.before}</span>
                ) : null}
                <span className="truncate text-gray-900 dark:text-white">
                  {line.after}
                </span>
              </dd>
            </div>
          ))}
        </dl>
      </li>
    ))}
  </ol>
)
