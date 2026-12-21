import { Text } from '@polar-sh/orbit'
import { ArrowUpRight } from '@polar-sh/orbit/icons'

const JOBS = [
  {
    category: 'Always Open',
    roles: [
      {
        role: 'Platform Engineering',
        link: 'https://jobs.ashbyhq.com/polar/0b058d3d-f00a-480c-9e3b-481aa8904f09',
      },
      {
        role: 'Product Engineering',
        link: 'https://jobs.ashbyhq.com/polar/d2f09190-24ec-444f-8642-98596af4a793',
      },
      {
        role: 'Merchant Operations',
        link: 'https://jobs.ashbyhq.com/polar/24a6409b-30e7-445a-b997-8411a5e75933',
      },
    ],
  },
]

export const OpenRoles = () => (
  <div className="flex flex-col gap-12">
    {JOBS.map(({ category, roles }) => (
      <div key={category} className="flex flex-col gap-8">
        <div className="flex max-w-2xl flex-col gap-4">
          <Text variant="heading-xxs" as="h3" color="inherit">
            {category}
          </Text>
          <span className="text-[#111112]/65">
            <Text variant="body" as="p" color="inherit" wrap="pretty">
              We hire when we meet exceptional people and review applications on
              a rolling basis. While this means we can&apos;t guarantee a
              specific response timeline, strong applications always get our
              attention.
            </Text>
          </span>
        </div>
        <ul className="grid gap-3 sm:grid-cols-3">
          {roles.map((job) => (
            <li key={job.link}>
              <a
                href={job.link}
                target="_blank"
                rel="noreferrer"
                className="group flex min-h-40 flex-col justify-between gap-10 rounded-lg bg-[#f4f4f4] p-6 outline-offset-2 transition-colors hover:bg-[#ececec] focus-visible:outline-2 focus-visible:outline-[#0a3cff]"
              >
                <Text variant="heading-xxs" as="span" color="inherit">
                  {job.role}
                </Text>
                <span className="flex size-9 items-center justify-center self-end rounded-full bg-white">
                  <ArrowUpRight size={14} />
                </span>
              </a>
            </li>
          ))}
        </ul>
      </div>
    ))}
  </div>
)
