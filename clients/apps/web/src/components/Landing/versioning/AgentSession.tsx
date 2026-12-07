const STEPS: { action: string; target: string; result?: React.ReactNode }[] = [
  { action: 'Read', target: 'polar.config.ts' },
  {
    action: 'Edit',
    target: 'polar.config.ts',
    result: (
      <span className="flex gap-3">
        <span className="text-emerald-500">+4</span>
        <span className="text-red-500">-2</span>
      </span>
    ),
  },
  {
    action: 'Run',
    target: 'polar config validate',
    result: '1 product changed, 1 benefit added',
  },
]

/** A coding agent making a pricing change: the request, what it did to the file, and what it reports back. */
export const AgentSession = () => (
  <div className="dark:bg-polar-900 dark:text-polar-500 flex w-full flex-col overflow-hidden rounded-lg bg-gray-50 font-mono text-sm leading-6 text-gray-500">
    <div className="dark:border-polar-800 flex gap-3 border-b border-gray-200 px-6 py-4 text-gray-900 dark:text-white">
      <span className="dark:text-polar-500 text-gray-400">&gt;</span>
      <span>Raise Pro to $39 and include priority support</span>
    </div>
    <ol className="flex flex-col gap-3 p-6">
      {STEPS.map((step) => (
        <li key={step.action} className="flex gap-3">
          <span className="mt-2 size-2 shrink-0 rounded-full bg-gray-900 dark:bg-white" />
          <div className="flex flex-col">
            <span>
              <span className="text-gray-900 dark:text-white">
                {step.action}
              </span>{' '}
              {step.target}
            </span>
            {step.result}
          </div>
        </li>
      ))}
    </ol>
    <div className="dark:border-polar-800 border-t border-gray-200 px-6 py-4 font-sans text-gray-900 dark:text-white">
      Pro goes to $39 and gains priority support. Customers on v2 keep paying
      $29. Publish it as v3?
    </div>
  </div>
)
