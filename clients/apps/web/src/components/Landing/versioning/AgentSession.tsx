import { Check } from '@polar-sh/orbit/icons'

const STEPS: { action: string; target: string; result: React.ReactNode }[] = [
  { action: 'Read', target: 'polar.config.ts', result: null },
  {
    action: 'Edited',
    target: 'polar.config.ts',
    result: (
      <span className="flex gap-2 tabular-nums">
        <span className="text-emerald-500">+4</span>
        <span className="text-red-500">-2</span>
      </span>
    ),
  },
  { action: 'Ran', target: 'polar config validate', result: '2 changes' },
]

/** A coding agent making a pricing change: the request, what it did to the file, and what it reports back. */
export const AgentSession = () => (
  <div className="dark:border-polar-800 dark:text-polar-500 flex w-full flex-col rounded-lg border border-gray-200 text-sm text-gray-500">
    <p className="px-5 py-4 text-gray-900 dark:text-white">
      Raise Pro to $39 and include priority support
    </p>
    <ol className="dark:border-polar-800 flex flex-col border-y border-gray-200 px-5 py-2">
      {STEPS.map((step) => (
        <li key={step.action} className="flex items-center gap-3 py-2">
          <Check size={14} className="shrink-0" aria-hidden />
          <span className="dark:text-polar-200 text-gray-700">
            {step.action}
          </span>
          <span className="min-w-0 flex-1 truncate font-mono text-[13px]">
            {step.target}
          </span>
          {step.result}
        </li>
      ))}
    </ol>
    <p className="px-5 py-4">
      Pro goes to $39 and gains priority support. Customers on v2 keep paying
      $29. Publish it as v3?
    </p>
  </div>
)
