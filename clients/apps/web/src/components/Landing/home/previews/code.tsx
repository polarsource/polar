import { Text } from '@polar-sh/orbit'
import { twMerge } from 'tailwind-merge'
import { Headline, Label, Row, Window } from './Window'

type Sign = '+' | '-' | ' '

const LINES: [Sign, string][] = [
  [' ', 'products: ({ product, fixed, meter }) => ({'],
  [' ', "  pro: product('Pro')"],
  [' ', '    .prices('],
  ['-', '      fixed().amount(usd(29)),'],
  ['+', '      fixed().amount(usd(39)),'],
  [' ', "      meter('reviews').flat().amount(usd(1)),"],
  [' ', '    )'],
  [' ', "    .recurring('monthly')"],
  [' ', "    .grants(['included_reviews']),"],
  [' ', '}),'],
]

const LINE: Record<Sign, string> = {
  '+': 'bg-[#dcefe2] text-[#17633a]',
  '-': 'bg-[#f6dfdd] text-[#9a2f27]',
  ' ': 'text-[#6b6c6e]',
}

/** One price changed in the config file, beside the version it becomes. */
export const ConfigPreview = () => (
  <Window>
    <div className="flex w-full flex-col md:flex-row">
      <div className="flex min-w-0 flex-col gap-5 py-6 md:flex-[3] md:py-10">
        <div className="px-6 md:px-10">
          <Label>polar.config.ts</Label>
        </div>
        <div className="flex flex-col">
          {LINES.map(([sign, line]) => (
            <div
              key={line}
              className={twMerge(
                'flex gap-4 px-6 py-1 whitespace-pre md:px-10',
                LINE[sign],
              )}
            >
              <Text variant="default" as="span" color="inherit" monospace>
                {sign}
              </Text>
              <Text variant="default" as="span" color="inherit" monospace>
                {line}
              </Text>
            </div>
          ))}
        </div>
      </div>
      <div className="flex flex-col gap-8 border-[#ececec] p-6 max-md:border-t md:flex-[2] md:border-l md:p-10">
        <Headline name="Published" value="Version 12" />
        <div className="flex flex-col">
          <Row name="New customers" value="$39.00" />
          <Row name="Existing customers" value="$29.00" />
          <Row name="Previous" value="Version 11" muted />
        </div>
      </div>
    </div>
  </Window>
)
