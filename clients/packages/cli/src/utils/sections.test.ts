import { beforeEach, describe, expect, test } from 'vitest'
import {
  restart,
  section,
  sectionClose,
  sectionOpen,
  sectionRows,
} from '@/utils/sections'
import { stripAnsi } from '@/utils/test-utils/cli'
import * as ui from '@/utils/ui'

const plain = (lines: ReadonlyArray<string>) => stripAnsi(lines.join('\n'))

describe('sections', () => {
  beforeEach(restart)

  test('numbers sections in the order they are made', () => {
    expect(plain(section('Summary', '  one'))).toMatch(
      /^\n {2}01 \/ Summary\n {2}╭─+╮\n {2}│ {2}one *│\n {2}╰─+╯$/,
    )
    expect(plain(sectionOpen('Next'))).toMatch(/^\n {2}02 \/ Next\n {2}╭─+╮$/)
    expect(plain(section('Issues', '  two'))).toContain('03 / Issues')
  })

  test('starts again from one for the next command', () => {
    section('Summary', '  one')
    restart()

    expect(plain(section('Summary', '  one'))).toContain('01 / Summary')
  })

  test('tints the title and the border, not the number', () => {
    const [, title, box] = section('Conflict', '  body', ui.yellow)

    expect(stripAnsi(title ?? '')).toBe('  01 / Conflict')
    expect(stripAnsi(box ?? '')).toMatch(/^ {2}╭─+╮\n/)
  })

  test('draws the rows and the end of an open section', () => {
    expect(plain([...sectionRows('  row'), sectionClose()])).toMatch(
      /^ {2}│ {2}row *│\n {2}╰─+╯$/,
    )
  })
})
