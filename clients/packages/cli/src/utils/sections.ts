import * as ui from '@/utils/ui'

type Tint = (text: string) => string

let shown = 0

export const restart = () => {
  shown = 0
}

const numbered = (title: string) => {
  shown += 1
  return ui.heading(`${ui.dim(`${String(shown).padStart(2, '0')} /`)} ${title}`)
}

export const heading = (title: string) => ui.heading(title)

export const section = (title: string, body: string, tint?: Tint) => [
  ui.blank,
  numbered(tint ? tint(title) : title),
  ui.box(body, tint),
]

export const sectionOpen = (title: string) => [
  ui.blank,
  numbered(title),
  ui.boxTop(),
]

export const sectionRows = (line: string) => ui.boxRows(line)

export const sectionClose = () => ui.boxBottom()
