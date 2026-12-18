export type TokenKind =
  | 'plain'
  | 'comment'
  | 'string'
  | 'keyword'
  | 'command'
  | 'flag'
  | 'number'
  | 'property'

export type Token = [kind: TokenKind, text: string]

const STRING = `"[^"]*"|'[^']*'`

const SHELL = new RegExp(
  `(?<comment>^#.*)|(?<string>${STRING})|(?<command>^[a-z]+)|(?<flag>(?<=\\s)--?[A-Za-z-]+)|(?<keyword>[|])`,
  'g',
)
const SCRIPT = new RegExp(
  `(?<comment>//.*)|(?<string>${STRING})|(?<keyword>\\b(?:import|from|const|await|export|return)\\b)|(?<number>\\b\\d+\\b)|(?<property>\\b[A-Za-z_]+(?=:))`,
  'g',
)

/** Splits a line of shell or TypeScript into coloured pieces. Enough for the short samples on this page. */
export const highlight = (line: string, language: 'shell' | 'ts'): Token[] => {
  const tokens: Token[] = []
  let from = 0
  for (const match of line.matchAll(language === 'shell' ? SHELL : SCRIPT)) {
    if (match.index > from)
      tokens.push(['plain', line.slice(from, match.index)])
    const kind = Object.entries(match.groups ?? {}).find(
      ([, text]) => text !== undefined,
    )?.[0] as TokenKind
    tokens.push([kind, match[0]])
    from = match.index + match[0].length
  }
  if (from < line.length) tokens.push(['plain', line.slice(from)])
  return tokens
}
