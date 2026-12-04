import { CHANGES, Output } from './kit'

interface Stage {
  command: string
  lines: [string, string][]
  state: string
  dot: string
  title: string
  description: string
}

const STAGES: Stage[] = [
  {
    command: 'polar config validate',
    lines: CHANGES,
    state: 'Nothing changed',
    dot: 'dark:bg-polar-600 bg-gray-300',
    title: 'Validate',
    description:
      'Compares the file with what is live and lists every change. It changes nothing.',
  },
  {
    command: 'polar config draft',
    lines: [
      [
        '',
        'Products, benefits, meters and settings are saved to the draft catalog.',
      ],
      ['', 'Run polar config publish to make it live.'],
    ],
    state: 'v3 saved as a draft',
    dot: 'bg-gray-900 dark:bg-white',
    title: 'Draft',
    description:
      'Saves the changes to a draft. Nothing a customer sees changes yet.',
  },
  {
    command: 'polar config publish',
    lines: [
      [
        '',
        'v3 is live for Acme. Existing customers stay on their current versions.',
      ],
    ],
    state: 'v3 is live',
    dot: 'bg-emerald-500',
    title: 'Publish',
    description:
      'Makes the draft the current version. New checkouts sell it from then on.',
  },
]

/** A change on its way from the file to customers: each command, what it prints, and what is true afterwards. */
export const Pipeline = () => (
  <ol className="grid w-full grid-cols-1 gap-x-8 gap-y-12 md:grid-cols-3">
    {STAGES.map((stage) => (
      <li key={stage.command} className="flex flex-col gap-6">
        <div className="dark:bg-polar-900 dark:text-polar-500 flex flex-1 flex-col overflow-hidden rounded-lg bg-gray-50 font-mono text-sm leading-6 text-gray-500">
          <div className="flex min-h-56 flex-1 flex-col gap-4 p-6">
            <div className="flex gap-3 text-gray-900 dark:text-white">
              <span className="dark:text-polar-500 text-gray-400">$</span>
              <span>{stage.command}</span>
            </div>
            <Output lines={stage.lines} />
            <div className="flex items-center gap-3">
              <span className="dark:text-polar-500 text-gray-400">$</span>
              <span className="dark:bg-polar-500 h-4 w-2 bg-gray-400" />
            </div>
          </div>
          <div className="dark:border-polar-800 flex items-center gap-3 border-t border-gray-200 px-6 py-4">
            <span className={`size-2 shrink-0 rounded-full ${stage.dot}`} />
            <span className="text-gray-900 dark:text-white">{stage.state}</span>
          </div>
        </div>
        <div className="flex flex-col gap-1 pr-6">
          <span className="text-base">{stage.title}</span>
          <span className="dark:text-polar-500 text-base text-pretty text-gray-500">
            {stage.description}
          </span>
        </div>
      </li>
    ))}
  </ol>
)
