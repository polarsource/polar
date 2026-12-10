import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { Avatar } from './Avatar'

const render = (name: string | null | undefined) =>
  renderToStaticMarkup(createElement(Avatar, { name, avatar_url: null }))

describe('Avatar', () => {
  it('renders initials from the first and last name', () => {
    expect(render('Jane Mary Doe')).toContain('<span>JD</span>')
  })

  it('renders without initials when the name is missing', () => {
    expect(render(undefined)).toContain('<span></span>')
    expect(render(null)).toContain('<span></span>')
  })
})
