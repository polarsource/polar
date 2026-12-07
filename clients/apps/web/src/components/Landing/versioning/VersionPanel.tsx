import { DiffTable, type DiffItem } from './DiffFigure'

export const VERSIONS = [
  { name: 'Version 3', summary: '2 changes', current: true },
  { name: 'Version 2', summary: '1 change' },
  { name: 'Version 1', summary: 'First catalog' },
]

export const PRODUCTS: DiffItem[] = [
  {
    name: 'Pro',
    change: 'changed',
    fields: [
      { change: 'changed', label: 'Price', before: '$29.00', after: '$39.00' },
      { change: 'added', label: 'Benefits', after: 'Priority support' },
    ],
  },
]

export const BENEFITS: DiffItem[] = [
  {
    name: 'Priority support',
    change: 'added',
    fields: [
      { change: 'added', label: 'Type', after: 'Custom' },
      { change: 'added', label: 'Note', after: 'Replies within four hours' },
    ],
  },
]

/** A version as the dashboard shows it: the versions down the side, the selected one's changes beside them. */
export const VersionPanel = () => (
  <div className="dark:bg-polar-900 flex w-full flex-col overflow-hidden rounded-lg bg-gray-50 text-sm">
    <div className="dark:border-polar-800 flex items-center justify-between gap-4 border-b border-gray-200 px-6 py-4">
      <div className="flex items-center gap-3">
        <span>Version 3</span>
        <span className="dark:text-polar-500 flex items-center gap-2 text-gray-500">
          <span className="size-2 rounded-full bg-emerald-500" />
          Current
        </span>
      </div>
      <span className="dark:text-polar-500 text-gray-500">
        1 changed, 1 added
      </span>
    </div>
    <div className="flex">
      <ol className="dark:border-polar-800 hidden w-44 shrink-0 flex-col gap-1 border-r border-gray-200 p-3 md:flex">
        {VERSIONS.map((version) => (
          <li
            key={version.name}
            className={`flex flex-col rounded-md px-3 py-2 ${version.current ? 'dark:bg-polar-800 bg-gray-200' : ''}`}
          >
            <span
              className={
                version.current ? '' : 'dark:text-polar-400 text-gray-600'
              }
            >
              {version.name}
            </span>
            <span className="dark:text-polar-500 text-gray-500">
              {version.summary}
            </span>
          </li>
        ))}
      </ol>
      <div className="flex min-w-0 flex-1 flex-col gap-8 p-6 md:p-8">
        <DiffTable title="Products" items={PRODUCTS} />
        <DiffTable title="Benefits" items={BENEFITS} />
      </div>
    </div>
  </div>
)
