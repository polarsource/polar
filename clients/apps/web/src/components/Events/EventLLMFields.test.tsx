import { schemas } from '@polar-sh/client'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { EventLLMFields } from './EventLLMFields'

const llm: schemas['LLMMetadata'] = {
  vendor: 'anthropic',
  model: 'claude',
  input_tokens: 1000,
  uncached_input_tokens: 400,
  cache_read_input_tokens: 600,
  output_tokens: 300,
  total_tokens: 1300,
}

describe('EventLLMFields', () => {
  it('collapses the input breakdown until the row is clicked', () => {
    render(<EventLLMFields llm={llm} />)

    const input = screen.getByRole('button', { name: /Input/ })
    expect(input).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('Cache read')).toBeNull()

    fireEvent.click(input)

    expect(input).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('Cache read')).toBeInTheDocument()
    expect(
      document.getElementById(input.getAttribute('aria-controls')!),
    ).toHaveTextContent('Cache read600')
  })

  it('renders rows without a breakdown as plain fields', () => {
    render(<EventLLMFields llm={llm} />)

    expect(screen.queryByRole('button', { name: /Output/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Total/ })).toBeNull()
    expect(screen.getByText('Output')).toBeInTheDocument()
  })
})
