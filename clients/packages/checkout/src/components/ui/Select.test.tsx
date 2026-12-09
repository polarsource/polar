import { fireEvent, render, screen } from '@testing-library/react'
import { beforeAll, describe, expect, it } from 'vitest'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from './Select'

beforeAll(() => {
  window.HTMLElement.prototype.scrollIntoView ??= () => {}
  window.HTMLElement.prototype.hasPointerCapture ??= () => false
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
})

const openSelectInside = (scopeClassName?: string) => {
  render(
    <div className={scopeClassName}>
      <Select>
        <SelectTrigger>
          <SelectValue placeholder="Country" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="SE">Sweden</SelectItem>
        </SelectContent>
      </Select>
    </div>,
  )
  fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Enter' })
  return screen.getByRole('listbox')
}

describe('SelectContent', () => {
  it('takes the dark theme of a trigger inside a dark scope', () => {
    const listbox = openSelectInside('dark')

    expect(listbox.closest('.dark')).toBe(listbox)
  })

  it('stays light when the trigger is outside a dark scope', () => {
    expect(openSelectInside()).not.toHaveClass('dark')
  })
})
