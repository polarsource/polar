import { Text } from '@polar-sh/orbit'

const WITHOUT = 'Without real-time usage'
const WITH = 'With Polar'

const MOMENTS = [
  {
    moment: 'Credits hit zero during a burst',
    without:
      'Parallel requests get through, and you pay the model provider even when credits hit zero',
    polar:
      'Every check sees events tracked a moment earlier, so access stops at zero',
  },
  {
    moment: 'A user runs low mid-task',
    without: "The upgrade prompt arrives by email, after they've left",
    polar:
      "The app knows the balance and offers a top-up while they're still in the task",
  },
  {
    moment: 'A heavy user on a flat plan',
    without:
      "Your margins erode, but you only find out when the model provider's invoice arrives",
    polar:
      'Usage is known per request, so you can downgrade the model or rate-limit in time',
  },
  {
    moment: 'An agent makes 50 calls per task',
    without:
      'A billing round trip on each step slows the agent, so teams skip the checks',
    polar: 'Budget checks per agent, run or team add one Redis call each',
  },
  {
    moment: 'A customer opens their usage page',
    without: 'Numbers lag reality and the invoice surprises them',
    polar: "The meter they see is the meter they're billed on",
  },
  {
    moment: 'Your billing provider is down',
    without: 'Access checks stall, and their incident becomes yours',
    polar:
      'Checks keep answering from your Redis; events sync when Polar is back',
  },
  {
    moment: 'Growth wants to test a new tier',
    without:
      'Every change touches counters your engineering team built and maintains',
    polar:
      'Meters are defined once in a Pricing as Code file and run in your app automatically so you can see how expensive each feature is',
  },
]

const ROW = 'grid gap-x-8 md:grid-cols-[1fr_1.35fr_1.35fr]'
const RAISED = 'dark:bg-polar-900 bg-gray-50'
const RULE = 'dark:border-polar-700 border-gray-200'

/** A ring for what goes wrong, a filled dot for what Polar does instead. */
const Mark = ({ filled = false }: { filled?: boolean }) => (
  <span
    aria-hidden
    className={`mt-[0.5em] size-2 shrink-0 rounded-full ${filled ? 'bg-black dark:bg-white' : 'dark:border-polar-500 border border-gray-400'}`}
  />
)

const Label = ({ children }: { children: string }) => (
  <span className="md:hidden">
    <Text variant="default" as="span" color="muted">
      {children}
    </Text>
  </span>
)

/** The moments where a billing check matters, each with what happens without real-time usage and what happens with Polar. The Polar column is raised so it reads as one answer down the page. */
export const MomentsCompared = () => (
  <div className="not-prose my-12 lg:-mx-32">
    <div className={`${ROW} max-md:hidden`}>
      <div className="pb-4" />
      <div className="pt-6 pb-4">
        <Text variant="body" as="span" color="muted">
          {WITHOUT}
        </Text>
      </div>
      <div className={`${RAISED} rounded-t-2xl px-6 pt-6 pb-4`}>
        <Text variant="body" as="span">
          {WITH}
        </Text>
      </div>
    </div>
    <ul className="flex flex-col max-md:gap-10">
      {MOMENTS.map(({ moment, without, polar }, index) => (
        <li key={moment} className={`${ROW} max-md:gap-y-4`}>
          <div className={`${RULE} md:border-t md:py-5`}>
            <Text variant="body" as="h4" wrap="balance">
              {moment}
            </Text>
          </div>
          <div className={`${RULE} flex flex-col gap-1 md:border-t md:py-5`}>
            <Label>{WITHOUT}</Label>
            <span className="flex gap-3">
              <Mark />
              <Text variant="body" as="p" color="muted" wrap="pretty">
                {without}
              </Text>
            </span>
          </div>
          <div
            className={`${RAISED} flex flex-col gap-1 max-md:rounded-2xl max-md:p-5 md:px-6 ${index === MOMENTS.length - 1 ? 'md:rounded-b-2xl md:pb-2' : ''}`}
          >
            <span
              className={`${RULE} flex h-full flex-col gap-1 md:border-t md:py-5`}
            >
              <Label>{WITH}</Label>
              <span className="flex gap-3">
                <Mark filled />
                <Text variant="body" as="p" wrap="pretty">
                  {polar}
                </Text>
              </span>
            </span>
          </div>
        </li>
      ))}
    </ul>
  </div>
)
