import { Console, Duration, Effect, Terminal } from 'effect'
import { LOGOMARK, banner } from '@/utils/logo'
import * as ui from '@/utils/ui'

type Caption = readonly [text: string, style: (text: string) => string]
type Paint = (target: string, row: number, column: number) => string

interface View {
  readonly columns: number
  readonly rows: number
  readonly top: number
  readonly left: number
  readonly quiet: number
}

const FRAME = Duration.millis(16)
const SHADES = ['░', '▒', '▓']
const FADES = SHADES.toReversed()
const APPEAR_RATE = 1.5
const VANISH_RATE = 2.5
const TYPE_DELAY = 24
const HOLD = 110
const LEAVE = 24
const SPEEDS = [0.5, 1]
const MIN_COLUMNS = 64
const CAPTION_GAP = 2
const MARGIN = 2
const PLUS_ROWS = 6
const PLUS_COLUMNS = 12
const PLUS_FADE = 36
const TWINKLE = 9
const LIT_SHARE = 0.07

const doubled = (row: string, filled: string) =>
  [...row].map((cell) => (filled.includes(cell) ? '██' : '  ')).join('')

const BIG = LOGOMARK.flatMap((row) => [doubled(row, '█▀'), doubled(row, '█▄')])
const BIG_WIDTH = Math.max(...BIG.map((row) => row.length))

const steps = (count: number) =>
  Array.from({ length: count }, (_, index) => index + 1)

const noise = (seed: number) => {
  const value = Math.sin(seed * 12.9898) * 43758.5453
  return value - Math.floor(value)
}

const sweepTicks = (lines: ReadonlyArray<string>, rate: number) =>
  Math.ceil(
    (lines.length +
      Math.max(...lines.map((line) => line.length)) +
      SHADES.length * 2) /
      rate,
  )

const appearing =
  (progress: number): Paint =>
  (target, row, column) => {
    const age = progress - row - column
    if (age <= 0 || target === ' ') return ' '
    return SHADES[Math.floor((age - 1) / 2)] ?? target
  }

const vanishing =
  (progress: number): Paint =>
  (target, row, column) => {
    const age = progress - row - column
    if (target === ' ') return ' '
    return age <= 0 ? target : (FADES[Math.floor((age - 1) / 2)] ?? ' ')
  }

const grid = (size: number, step: number, shift: number) => {
  const first = (Math.floor(size / 2) + shift) % step
  return Array.from(
    { length: Math.ceil((size - first) / step) },
    (_, index) => first + index * step,
  )
}

const points = (view: View) =>
  [0, 0.5].flatMap((shift) =>
    grid(view.rows, PLUS_ROWS, shift * PLUS_ROWS).flatMap((row) =>
      grid(view.columns - 1, PLUS_COLUMNS, shift * PLUS_COLUMNS).map(
        (column) => [row, column] as const,
      ),
    ),
  )

const pluses = (view: View, tick: number, closeAt: number) => {
  const field = new Map<number, string>()
  const limit = Math.hypot(view.rows / 2, view.columns / 4) + 1
  const reached = (tick / PLUS_FADE) * limit
  const cleared = ((tick - closeAt) / LEAVE) * limit
  for (const [row, column] of points(view)) {
    const key = row * view.columns + column
    const distance = Math.hypot(
      row - view.rows / 2,
      (column - view.columns / 2) / 2,
    )
    const lit = noise(key + Math.floor(tick / TWINKLE) * 7919) < LIT_SHARE
    if (distance < reached && distance > cleared) {
      field.set(key, lit ? '+' : ui.dim('+'))
    }
  }
  return field
}

const quiet = (view: View, row: number, column: number) =>
  row >= view.top - 2 &&
  row <= view.quiet &&
  Math.abs(column - view.columns / 2) <= BIG_WIDTH / 2 + 8

const screen = (view: View, tick: number, closeAt: number, paint: Paint) => {
  const field = pluses(view, tick, closeAt)
  const cell = (row: number, column: number) => {
    const target = BIG[row - view.top]?.[column - view.left] ?? ' '
    const mark = paint(target, row - view.top, column - view.left)
    if (mark !== ' ' || quiet(view, row, column)) return mark
    return field.get(row * view.columns + column) ?? ' '
  }
  return Array.from(
    { length: view.rows },
    (_, row) =>
      `${ui.cursorTo(row + 1, 1)}${Array.from(
        { length: view.columns - 1 },
        (_, column) => cell(row, column),
      ).join('')}`,
  ).join('')
}

const speed = (index: number) => SPEEDS[Math.min(index, 1)] ?? 1

const typing = (
  captions: ReadonlyArray<Caption>,
  columns: number,
  top: number,
) => {
  const durations = captions.map(([text], index) =>
    Math.ceil(text.length / speed(index)),
  )
  const starts = durations.map(
    (_, index) =>
      TYPE_DELAY +
      durations.slice(0, index).reduce((total, ticks) => total + ticks, 0),
  )
  const line = (index: number, tick: number) => {
    const [text, style] = captions[index] ?? ['', ui.dim]
    const elapsed = tick - (starts[index] ?? 0)
    const visible = Math.max(Math.min(elapsed * speed(index), text.length), 0)
    const cursor = elapsed > 0 && visible < text.length ? '▌' : ' '
    const column = Math.floor((columns - text.length) / 2) + 1
    return `${ui.cursorTo(top + index, column)}${style(text.slice(0, visible))}${cursor}`
  }
  return {
    ticks:
      TYPE_DELAY + durations.reduce((total, ticks) => total + ticks, 0) + HOLD,
    frame: (tick: number) =>
      captions.map((_, index) => line(index, tick)).join(''),
  }
}

const height = (captions: number) => BIG.length + CAPTION_GAP + captions

const frames = (
  captions: ReadonlyArray<Caption>,
  columns: number,
  rows: number,
) => {
  const top = Math.floor((rows - height(captions.length)) / 2)
  const view: View = {
    columns,
    rows,
    top,
    left: Math.floor((columns - BIG_WIDTH) / 2),
    quiet: top + height(captions.length),
  }
  const text = typing(captions, columns, top + BIG.length + CAPTION_GAP + 1)
  const closeAt = text.ticks
  const mark = (tick: number) =>
    tick < closeAt
      ? appearing(tick * APPEAR_RATE)
      : vanishing((tick - closeAt) * VANISH_RATE)
  return [
    ...steps(closeAt + LEAVE).map(
      (tick) =>
        `${screen(view, tick, closeAt, mark(tick))}${tick < closeAt ? text.frame(tick) : ''}`,
    ),
    ...steps(sweepTicks(LOGOMARK, 2)).map((step) =>
      LOGOMARK.map(
        (line, row) =>
          `${ui.cursorTo(row + 2, ui.INDENT.length + 1)}${[...line]
            .map((target, column) => appearing(step * 2)(target, row, column))
            .join('')}`,
      ).join(''),
    ),
  ]
}

const play = (captions: ReadonlyArray<Caption>) =>
  Effect.gen(function* () {
    const terminal = yield* Terminal.Terminal
    const { columns, rows } = process.stdout
    yield* terminal.display(
      `${'\n'.repeat(rows)}${ui.cursorTo(1, 1)}${ui.hideCursor}`,
    )
    yield* Effect.forEach(frames(captions, columns, rows), (frame) =>
      terminal.display(frame).pipe(Effect.andThen(Effect.sleep(FRAME))),
    )
    yield* terminal.display(ui.cursorTo(1, 1))
  }).pipe(
    Effect.onInterrupt(() =>
      Effect.sync(() => {
        process.stdout.write(`${ui.cursorTo(1, 1)}${ui.clearBelow}`)
      }),
    ),
    Effect.ensuring(
      Effect.sync(() => {
        process.stdout.write(ui.showCursor)
      }),
    ),
    Effect.ignore,
  )

const fits = (captions: number) =>
  process.stdout.isTTY &&
  process.stdout.columns >= MIN_COLUMNS &&
  process.stdout.rows >= height(captions) + MARGIN * 2

export const intro = (captions: ReadonlyArray<Caption>) =>
  Effect.gen(function* () {
    if (fits(captions.length)) yield* play(captions)
    yield* Console.log(
      [ui.blank, ...banner(captions.map(([text, style]) => style(text)))].join(
        '\n',
      ),
    )
  })
