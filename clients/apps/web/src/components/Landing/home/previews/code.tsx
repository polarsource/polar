import { Text } from '@polar-sh/orbit'
import { twMerge } from 'tailwind-merge'
import { highlight, type TokenKind } from '../highlight'
import { Headline, Label, Row, State, Window } from './Window'

type Sign = '+' | '-' | ' '

const LINES: [Sign, number, string][] = [
  [' ', 14, 'products: ({ product, fixed, meter }) => ({'],
  [' ', 15, "  pro: product('Pro')"],
  [' ', 16, '    .prices('],
  ['-', 17, '      fixed().amount(usd(29)),'],
  ['+', 17, '      fixed().amount(usd(39)),'],
  [' ', 18, "      meter('reviews').flat().amount(usd(1)),"],
  [' ', 19, '    )'],
  [' ', 20, "    .recurring('monthly')"],
  [' ', 21, "    .grants(['included_reviews']),"],
  [' ', 22, '}),'],
]

const LINE: Record<Sign, string> = {
  '+': 'bg-[#eaf7ef]',
  '-': 'bg-[#fdeeed]',
  ' ': '',
}

const SIGN: Record<Sign, string> = {
  '+': 'text-[#0d8a45]',
  '-': 'text-[#d13438]',
  ' ': '',
}

/** The part of a changed line that changed, picked out from the rest of it. */
const CHANGED: Record<Sign, string> = {
  '+': 'rounded-[3px] bg-[#bfe9cf] text-[#0b6b36] shadow-[0_0_0_2px_#bfe9cf]',
  '-': 'rounded-[3px] bg-[#fbd2cf] text-[#b3282c] line-through decoration-[#b3282c]/50 shadow-[0_0_0_2px_#fbd2cf]',
  ' ': '',
}

const AMOUNT = /^\d+$/

const COLOR: Record<TokenKind, string> = {
  plain: 'text-[#3b3c3e]',
  comment: 'text-[#9a9b9d]',
  string: 'text-[#17633a]',
  keyword: 'text-[#6d4bc4]',
  command: 'text-[#6d4bc4]',
  flag: 'text-[#6b6c6e]',
  number: 'text-[#a3541a]',
  property: 'text-[#1f5fa8]',
}

const Mono = ({ className, text }: { className?: string; text: string }) => (
  <span className={className}>
    <Text variant="default" as="span" color="inherit" monospace>
      {text}
    </Text>
  </span>
)

/** One price changed in the config file, beside the version it becomes. */
export const ConfigPreview = () => (
  <Window>
    <div className="flex w-full flex-col md:flex-row">
      <div className="flex min-w-0 flex-col gap-5 p-6 md:flex-[2] md:p-10">
        <div className="flex items-center justify-between gap-6">
          <Label>polar.config.ts</Label>
          <span className="flex gap-3">
            <Mono className="text-[#0d8a45]" text="+1" />
            <Mono className="text-[#d13438]" text="−1" />
          </span>
        </div>
        <div className="flex flex-col overflow-hidden rounded-xl bg-white py-3 shadow-[0_1px_2px_rgba(17,17,18,0.04),0_8px_24px_-12px_rgba(17,17,18,0.12)]">
          {LINES.map(([sign, number, line]) => (
            <div key={`${sign}${number}`} className="px-2 py-px">
              <div
                className={twMerge(
                  'grid grid-cols-[1.25rem_0.75rem_1fr] gap-2 rounded-md px-2 py-1 whitespace-pre',
                  LINE[sign],
                )}
              >
                <Mono
                  className="text-right text-[#b4b5b6] tabular-nums"
                  text={String(number)}
                />
                <Mono className={SIGN[sign]} text={sign} />
                <span className="min-w-0 overflow-hidden [mask-image:linear-gradient(to_right,#000_calc(100%-2rem),transparent)]">
                  {highlight(line, 'ts').map(([kind, text], at) => (
                    <Mono
                      key={at}
                      className={twMerge(
                        COLOR[kind],
                        sign === '-' && 'opacity-60',
                        sign !== ' ' &&
                          AMOUNT.test(text) &&
                          `opacity-100 ${CHANGED[sign]}`,
                      )}
                      text={text}
                    />
                  ))}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="flex flex-col gap-8 border-[#ececec] p-6 max-md:border-t md:flex-[1] md:border-l md:p-10">
        <div className="flex items-start justify-between gap-4">
          <Headline name="Catalog" value="Version 12" />
          <State>Published</State>
        </div>
        <div className="flex flex-col">
          <Row name="New customers" value="$39.00" />
          <Row name="Existing customers" value="$29.00" />
          <Row name="Previous" value="Version 11" muted />
        </div>
      </div>
    </div>
  </Window>
)
