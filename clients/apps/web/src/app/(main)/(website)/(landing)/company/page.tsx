import LogoType from '@/components/Brand/logos/LogoType'
import { StaticImage } from '@/components/Image/StaticImage'
import { TextRings } from '@/components/Landing/graphics/TextRings'
import { PillLink, TitledGround } from '@/components/Landing/home/ground'
import { PageHero } from '@/components/Landing/home/PageHero'
import { Polestar } from '@/components/Landing/home/Polestar'
import { Showcase } from '@/components/Landing/home/Showcase'
import { Button, Text } from '@polar-sh/orbit'
import type { PropsWithChildren } from 'react'
import { HowWeWork } from './HowWeWork'
import { investors } from './investors'
import { OpenRoles } from './OpenRoles'
import { TeamCarouselWrapper } from './TeamCarouselWrapper'

const MISSION = [
  'Billing was built for a world where a customer was a person, a product was a seat, and a price was set once a year.',
  'AI products are consumed by the token, by agents nobody is watching. Costs move hourly, pricing changes weekly, and every request has to decide whether an agent may keep going.',
  'Our mission is to make billing a function of events. Usage in, revenue out, with what every customer has used, is entitled to and costs to serve known the moment it happens. A finance layer that keeps pace with the products it bills.',
]

const Title = ({ lead, children }: PropsWithChildren<{ lead: string }>) => (
  <>
    {lead} <span className="block text-[#8a8b8d]">{children}</span>
  </>
)

export default function CompanyPage() {
  return (
    <article className="flex w-full flex-col font-[430] [&_:is(h2,h3,p,span)]:font-[430]!">
      <PageHero
        lead="Our company"
        title="The people behind Polar"
        actions={
          <a href="#open-roles">
            <Button size="lg">Join us</Button>
          </a>
        }
      >
        <Showcase
          tone="dark"
          statement={<span>Small team, big ambitions.</span>}
        >
          <TeamCarouselWrapper />
          <span
            aria-hidden
            className="absolute inset-x-0 bottom-0 h-1/3 bg-linear-to-t from-[#111112]/45 to-transparent"
          />
        </Showcase>
      </PageHero>

      <TitledGround title={<Title lead="Mission">billing = fn(events)</Title>}>
        <div className="flex flex-col gap-12 md:gap-16">
          <div className="flex max-w-2xl flex-col gap-6">
            {MISSION.map((paragraph) => (
              <Text
                key={paragraph}
                variant="heading-xs"
                as="p"
                color="inherit"
                wrap="pretty"
              >
                {paragraph}
              </Text>
            ))}
          </div>
          <div className="relative flex aspect-video w-full items-center justify-center overflow-hidden rounded-lg bg-[#ececec]">
            <StaticImage
              src="/assets/landing/company/Polar_Flow_03_No_Logo.jpg"
              alt=""
              fill
              className="object-cover"
              sizes="(min-width: 1280px) 60rem, 100vw"
            />
            <LogoType className="relative h-auto w-[17.75%] text-white" />
          </div>
        </div>
      </TitledGround>

      <Polestar />

      <TitledGround
        title={<Title lead="How we work">Fewer people, more ownership</Title>}
      >
        <HowWeWork />
      </TitledGround>

      <TitledGround
        title={<Title lead="Design">Taken as seriously as uptime</Title>}
        body={<PillLink href="/brand" label="Explore the brand" />}
      >
        <div className="grid gap-3 md:grid-cols-2">
          <div className="overflow-hidden rounded-lg bg-[#f4f4f4]">
            <TextRings />
          </div>
          <div className="relative aspect-square overflow-hidden rounded-lg bg-[#ececec]">
            <StaticImage
              src="/assets/brand/marketing/billboard_01.jpg"
              alt="Polar billboard reading 'Your customers 10x'd their usage overnight. Polar already invoiced for it.'"
              fill
              className="object-cover"
              sizes="(min-width: 768px) 30rem, 100vw"
            />
          </div>
        </div>
      </TitledGround>

      <TitledGround
        id="open-roles"
        title={<Title lead="Join us">Remote, senior, high ownership</Title>}
      >
        <OpenRoles />
      </TitledGround>

      <TitledGround
        title={<Title lead="Backers">Behind us since day one</Title>}
      >
        <ul className="grid grid-cols-2 gap-x-3 gap-y-6 md:grid-cols-4">
          {investors.map((investor) => (
            <li key={investor.name} className="flex flex-col">
              <Text variant="body" as="span" color="inherit">
                {investor.name}
              </Text>
              <Text variant="body" as="span" color="muted">
                {investor.company}
              </Text>
            </li>
          ))}
        </ul>
      </TitledGround>
    </article>
  )
}
