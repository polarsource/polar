type Sign = '+' | '-' | ' '

const LINES: [Sign, string][] = [
  [' ', 'benefits: ({ flag, custom }) => ({'],
  [' ', "  api_access: flag('API access'),"],
  ['+', "  priority_support: custom('Priority support')"],
  ['+', "    .note('Replies within four hours'),"],
  [' ', '}),'],
  [' ', 'products: ({ product, fixed }) => ({'],
  [' ', "  pro: product('Pro')"],
  ['-', '    .prices(fixed().amount(usd(29)))'],
  ['+', '    .prices(fixed().amount(usd(39)))'],
  [' ', "    .recurring('monthly')"],
  ['-', "    .grants(['api_access']),"],
  ['+', "    .grants(['api_access', 'priority_support']),"],
  [' ', '}),'],
]

const FIRST_LINE = 12

const ROW: Record<Sign, string> = {
  '+': 'bg-emerald-500/10',
  '-': 'bg-red-500/10',
  ' ': '',
}

const SIGN: Record<Sign, string> = {
  '+': 'text-emerald-500',
  '-': 'text-red-500',
  ' ': '',
}

const TOKEN = /('[^']*')|(\d+)|([A-Za-z_]+(?=\())|([A-Za-z_]+(?=:))/g

const TOKEN_COLOR = [
  'text-gray-600 dark:text-polar-300',
  'text-gray-900 dark:text-white',
  'text-gray-900 dark:text-white',
  'text-gray-700 dark:text-polar-200',
]

const highlight = (line: string) => {
  const parts: React.ReactNode[] = []
  let last = 0
  for (const match of line.matchAll(TOKEN)) {
    parts.push(line.slice(last, match.index))
    const kind = match.slice(1).findIndex(Boolean)
    parts.push(
      <span key={match.index} className={TOKEN_COLOR[kind]}>
        {match[0]}
      </span>,
    )
    last = match.index + match[0].length
  }
  parts.push(line.slice(last))
  return parts
}

/** The edit behind a version: the lines of polar.config.ts it removed and added. */
export const ConfigDiff = () => (
  <div className="dark:bg-polar-900 dark:text-polar-500 flex w-full flex-col overflow-hidden rounded-lg bg-gray-50 font-mono text-sm text-gray-500">
    <div className="dark:border-polar-800 flex items-center justify-between gap-4 border-b border-gray-200 px-6 py-4">
      <span className="text-gray-900 dark:text-white">polar.config.ts</span>
      <span className="flex gap-3">
        <span className="text-emerald-500">+4</span>
        <span className="text-red-500">-2</span>
      </span>
    </div>
    <div className="flex flex-1 flex-col overflow-x-auto py-4 leading-7">
      {LINES.map(([sign, line], index) => (
        <div
          key={FIRST_LINE + index}
          className={`flex min-w-max px-6 ${ROW[sign]}`}
        >
          <span
            className={`w-8 shrink-0 tabular-nums select-none ${SIGN[sign] || 'dark:text-polar-600 text-gray-400'}`}
          >
            {FIRST_LINE + index}
          </span>
          <span className={`w-5 shrink-0 ${SIGN[sign]}`}>{sign}</span>
          <span className="whitespace-pre">{highlight(line)}</span>
        </div>
      ))}
    </div>
  </div>
)
