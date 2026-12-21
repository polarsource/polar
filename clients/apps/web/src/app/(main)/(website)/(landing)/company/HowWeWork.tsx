import { Text } from '@polar-sh/orbit'

const PRINCIPLES = [
  {
    title: 'Own the outcome',
    description: 'Take problems end to end with high ownership & autonomy.',
  },
  {
    title: 'Build in the open',
    description:
      'Polar is open source. We build in public, with our community.',
  },
  {
    title: 'Obsess over developers',
    description: 'Great developer experience is the product.',
  },
  {
    title: 'Keep the team small',
    description: 'Fewer people with more ownership. Wear multiple hats.',
  },
  {
    title: 'Design by subtraction',
    description: "Say no often. Clarity comes from what's removed.",
  },
]

export const HowWeWork = () => (
  <ul className="grid gap-3 sm:grid-cols-2">
    {PRINCIPLES.map((principle) => (
      <li
        key={principle.title}
        className="flex min-h-44 flex-col justify-between gap-10 rounded-lg bg-[#f4f4f4] p-6 last:sm:col-span-2"
      >
        <Text variant="heading-xxs" as="h3" color="inherit">
          {principle.title}
        </Text>
        <span className="text-[#111112]/65">
          <Text variant="body" as="p" color="inherit" wrap="pretty">
            {principle.description}
          </Text>
        </span>
      </li>
    ))}
  </ul>
)
