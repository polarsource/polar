import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { hasMarkdownSyntax, LazyMarkdown } from './LazyMarkdown'

describe('hasMarkdownSyntax', () => {
  it.each([
    '**bold**',
    '[link](https://example.com)',
    '---',
    '==highlight==',
    '- item',
    '1. item',
    'line one\nline two',
    'visit www.example.com',
  ])('detects markdown in %j', (content) => {
    expect(hasMarkdownSyntax(content)).toBe(true)
  })

  it.each(['Your name', 'Company (optional)', 'e-mail address'])(
    'treats %j as plain text',
    (content) => {
      expect(hasMarkdownSyntax(content)).toBe(false)
    },
  )
})

describe('LazyMarkdown', () => {
  it('renders plain text without loading markdown', () => {
    const { container } = render(
      <LazyMarkdown options={{}}>Your name</LazyMarkdown>,
    )

    expect(container).toHaveTextContent('Your name')
  })

  it.each([
    ['---', 'hr'],
    ['==highlight==', 'mark'],
  ])('renders %j as markdown', async (content, tag) => {
    const { container, findByText } = render(
      <LazyMarkdown options={{}}>{`${content}\n\nLoaded`}</LazyMarkdown>,
    )

    await findByText('Loaded')
    expect(container.querySelector(tag)).not.toBeNull()
  })
})
