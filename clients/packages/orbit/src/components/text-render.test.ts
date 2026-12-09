import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@stylexjs/stylex', () => {
  const flatten = (styles: unknown[]): Record<string, unknown>[] =>
    styles.flatMap((s) =>
      Array.isArray(s) ? flatten(s) : s ? [s as Record<string, unknown>] : [],
    )
  const api = {
    defineVars: <T extends Record<string, unknown>>(obj: T) => obj,
    defineConsts: <T extends Record<string, unknown>>(obj: T) => obj,
    create: <T extends Record<string, unknown>>(obj: T) => obj,
    keyframes: () => 'pulse',
    props: (...styles: unknown[]) => {
      const merged: Record<string, unknown> = {}
      for (const style of flatten(styles)) {
        for (const [key, value] of Object.entries(style)) {
          merged[key] =
            typeof value === 'object' && value !== null
              ? (value as { default: unknown }).default
              : value
        }
      }
      return { className: 'sx', style: merged }
    },
  }
  return { default: api, ...api }
})

const { Text } = await import('../primitives/createText')
const { Heading } = await import('./Heading')

const render = (element: Parameters<typeof renderToStaticMarkup>[0]) =>
  renderToStaticMarkup(element)

describe('Text', () => {
  it('renders a p with the 14px default when bare', () => {
    const html = render(createElement(Text, null, 'x'))
    expect(html).toMatch(/^<p /)
    expect(html).toContain('font-size:0.875rem')
    expect(html).toContain('line-height:1.5')
  })

  it('never infers the element from fontSize', () => {
    const html = render(createElement(Text, { fontSize: 9 }, 'x'))
    expect(html).toMatch(/^<p /)
  })

  it('lets new props win over overlapping legacy props', () => {
    const html = render(
      createElement(
        Text,
        {
          weight: 'light',
          fontWeight: 'semibold',
          monospace: true,
          fontFamily: 'display',
        },
        'x',
      ),
    )
    expect(html).toContain('font-weight:600')
    expect(html).toContain('InterDisplay')
  })

  it('resolves legacy color names to the same token as the new name', () => {
    const legacy = render(createElement(Text, { color: 'muted' }, 'x'))
    const token = render(createElement(Text, { color: 'text-secondary' }, 'x'))
    expect(legacy).toBe(token)
  })

  it('drops the legacy multi-line truncate when lineClamp is set', () => {
    const html = render(createElement(Text, { truncate: 3, lineClamp: 1 }, 'x'))
    expect(html).not.toContain('-webkit-line-clamp:3')
    expect(html).toContain('white-space:nowrap')
  })

  it('emits a scoped stylesheet for responsive values', () => {
    const html = render(
      createElement(Text, { fontSize: { base: 2, md: 4 } }, 'x'),
    )
    expect(html).toMatch(/^<style>.*@media \(min-width: 768px\)/)
  })
})

describe('Heading', () => {
  it('renders the element for its level', () => {
    expect(render(createElement(Heading, { level: 3 }, 'x'))).toMatch(/^<h3 /)
  })

  it('defaults size from level and applies heading font features', () => {
    const html = render(createElement(Heading, { level: 2 }, 'x'))
    expect(html).toContain('font-size:3rem')
    expect(html).toContain('ss07')
  })

  it('takes size independently of level', () => {
    const html = render(createElement(Heading, { level: 1, size: 'xs' }, 'x'))
    expect(html).toMatch(/^<h1 /)
    expect(html).toContain('font-size:1.25rem')
  })

  it('lets any Text prop override the size defaults', () => {
    const html = render(
      createElement(
        Heading,
        { level: 2, fontSize: 4, fontFamily: 'mono' },
        'x',
      ),
    )
    expect(html).toContain('font-size:1.125rem')
    expect(html).toContain('GeistMono')
  })

  it('renders a non-heading element with heading styles when given as', () => {
    const html = render(
      createElement(Heading, { as: 'span', size: 'xxs' }, 'x'),
    )
    expect(html).toMatch(/^<span /)
    expect(html).toContain('font-size:1.125rem')
  })

  it('balances large sizes unless clamped', () => {
    const balanced = render(createElement(Heading, { level: 1 }, 'x'))
    const clamped = render(
      createElement(Heading, { level: 1, lineClamp: 1 }, 'x'),
    )
    expect(balanced).toContain('text-wrap:balance')
    expect(clamped).not.toContain('text-wrap:balance')
  })

  it('accepts inherit as a color', () => {
    const html = render(
      createElement(Heading, { level: 2, color: 'inherit' }, 'x'),
    )
    expect(html).not.toContain('color:')
  })
})
