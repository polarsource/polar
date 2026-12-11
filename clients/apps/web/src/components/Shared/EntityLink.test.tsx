import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { EntityLink } from './EntityLink'

describe('EntityLink', () => {
  it('renders a string href as is', () => {
    render(
      <EntityLink kind="period" href="/events?endDate=fixed">
        Period
      </EntityLink>,
    )

    expect(screen.getByRole('link')).toHaveAttribute(
      'href',
      '/events?endDate=fixed',
    )
  })

  it('works a function href out again when the link is pressed', () => {
    let calls = 0
    const href = () => `/events?endDate=${++calls}`
    render(
      <EntityLink kind="period" href={href}>
        Period
      </EntityLink>,
    )
    const link = screen.getByRole('link')
    expect(link).toHaveAttribute('href', '/events?endDate=1')

    fireEvent.pointerDown(link)
    expect(link).toHaveAttribute('href', '/events?endDate=2')

    fireEvent.keyDown(link, { key: 'Enter' })
    expect(link).toHaveAttribute('href', '/events?endDate=3')
  })
})
