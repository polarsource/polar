import { describe, expect, it, vi } from 'vitest'

vi.mock('@stylexjs/stylex', () => {
  const api = {
    defineVars: <T extends Record<string, unknown>>(obj: T) => obj,
    defineConsts: <T extends Record<string, unknown>>(obj: T) => obj,
    create: <T extends Record<string, unknown>>(obj: T) => obj,
    props: () => ({ className: '', style: {} }),
  }
  return { default: api, ...api }
})

const { resolveTypographyStyles } = await import('./text-resolvers')

describe('resolveTypographyStyles — scalar values use StyleX', () => {
  it('maps every token prop to its style', () => {
    const { stylexStyles, responsiveCSS } = resolveTypographyStyles(
      {
        fontSize: 3,
        fontWeight: 'medium',
        lineHeight: 'tight',
        fontFamily: 'mono',
        letterSpacing: 'wide',
        color: 'text-secondary',
        textAlign: 'center',
        textWrap: 'balance',
        fontVariantNumeric: 'tabular-nums',
        textDecoration: 'line-through',
      },
      'scope',
    )
    expect(stylexStyles).toEqual([
      { fontSize: '1rem' },
      { fontWeight: '500' },
      { lineHeight: '1.25' },
      { fontFamily: "'GeistMono', monospace" },
      { letterSpacing: '0.025em' },
      { color: expect.stringContaining('light-dark(') },
      { textAlign: 'center' },
      { textWrap: 'balance' },
      { fontVariantNumeric: 'tabular-nums' },
      { textDecoration: 'line-through' },
    ])
    expect(responsiveCSS).toBeNull()
  })

  it('resolves the text-inverse token', () => {
    const { stylexStyles } = resolveTypographyStyles(
      { color: 'text-inverse' },
      'scope',
    )
    expect(stylexStyles).toEqual([{ color: 'light-dark(#ffffff, #000000)' }])
  })

  it('returns nothing for an empty props object', () => {
    const resolved = resolveTypographyStyles({}, 'scope')
    expect(resolved.stylexStyles).toEqual([])
    expect(resolved.inlineStyle).toEqual({})
    expect(resolved.responsiveCSS).toBeNull()
  })
})

describe('resolveTypographyStyles — responsive values', () => {
  it('puts base in StyleX and breakpoints in scoped CSS', () => {
    const { stylexStyles, responsiveCSS } = resolveTypographyStyles(
      { fontSize: { base: 2, md: 4 }, fontFamily: { lg: 'display' } },
      'scope',
    )
    expect(stylexStyles).toEqual([{ fontSize: '0.875rem' }])
    expect(responsiveCSS).toContain('@media (min-width: 768px)')
    expect(responsiveCSS).toContain('font-size: 1.125rem')
    expect(responsiveCSS).toContain('@media (min-width: 1024px)')
    expect(responsiveCSS).toContain('font-family:')
  })

  it('supports pseudo-state keys', () => {
    const { responsiveCSS } = resolveTypographyStyles(
      { textDecoration: { base: 'none', hover: 'underline' } },
      'scope',
    )
    expect(responsiveCSS).toMatch(/:hover \{ text-decoration: underline \}/)
  })
})

describe('resolveTypographyStyles — lineClamp', () => {
  it('1 is a single-line ellipsis', () => {
    const { stylexStyles } = resolveTypographyStyles({ lineClamp: 1 }, 'scope')
    expect(stylexStyles).toEqual([
      { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
    ])
  })

  it('a mapped count uses the StyleX clamp', () => {
    const { stylexStyles } = resolveTypographyStyles({ lineClamp: 3 }, 'scope')
    expect(stylexStyles).toEqual([
      expect.objectContaining({ display: '-webkit-box', WebkitLineClamp: 3 }),
    ])
  })

  it('an unmapped count falls back to scoped CSS rather than inline styles', () => {
    const { stylexStyles, inlineStyle, responsiveCSS } =
      resolveTypographyStyles({ lineClamp: 9 }, 'scope')
    expect(stylexStyles).toEqual([])
    expect(inlineStyle).toEqual({})
    expect(responsiveCSS).toContain('-webkit-line-clamp: 9')
    expect(responsiveCSS).not.toContain('@media')
  })

  it('switches between single and multi-line per breakpoint', () => {
    const { responsiveCSS } = resolveTypographyStyles(
      { lineClamp: { base: 1, md: 3 } },
      'scope',
    )
    expect(responsiveCSS).toMatch(
      /@media \(min-width: 768px\) \{[^}]*-webkit-line-clamp: 3[^}]*white-space: normal/,
    )
  })
  it("clears a smaller breakpoint's multi-line clamp when shrinking to one line", () => {
    const { responsiveCSS } = resolveTypographyStyles(
      { lineClamp: { base: 3, md: 1 } },
      'scope',
    )
    const md = responsiveCSS?.match(
      /@media \(min-width: 768px\) \{[^}]*\}/,
    )?.[0]
    expect(md).toContain('display: block')
    expect(md).toContain('-webkit-line-clamp: none')
  })
})
