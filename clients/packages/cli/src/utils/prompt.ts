import { Console, Data, Effect, Stdio } from 'effect'
import { Prompt } from 'effect/cli'
import * as ui from '@/utils/ui'

const Action = Data.taggedEnum<Prompt.ActionDefinition>()

const theme = { prefix: `${ui.INDENT}?`, pointer: `${ui.INDENT}❯` }

interface SelectOptions<A> {
  readonly message: string
  readonly choices: ReadonlyArray<Prompt.SelectChoice<A>>
}

export const select = <A>(
  options: SelectOptions<A>,
  label: (value: A) => string,
) =>
  Prompt.run(Prompt.Select({ ...options, theme })).pipe(
    Effect.tap((value) => answered(options.message, label(value))),
  )

const HINTS = '↑↓ move · space toggle · a all · enter confirm'

interface Picking {
  readonly cursor: number
  readonly picked: ReadonlyArray<boolean>
}

const pickerFrame = <A>(options: SelectOptions<A>, state: Picking) => {
  const width = Math.max(
    ...options.choices.map(({ title }) => Bun.stringWidth(title)),
  )
  const limit = (process.stdout.columns || 80) - 1
  const rows = options.choices.map((choice, index) => {
    const current = index === state.cursor
    const label = `${state.picked[index] ? '◉' : '○'} ${ui.pad(choice.title, width)}`
    const note = choice.description
      ? `${ui.INDENT}${ui.dim(choice.description)}`
      : ''
    return ui.truncate(
      `${ui.INDENT}${current ? theme.pointer : `${ui.INDENT} `} ${current ? ui.cyan(label) : label}${note}`,
      limit,
    )
  })
  return [
    ui.blank,
    `${theme.prefix} ${ui.bold(options.message)}`,
    ...rows,
    ui.blank,
    `${ui.INDENT}${ui.INDENT}${ui.INDENT}${ui.dim(HINTS)}`,
  ]
}

const pickerAction = <A>(
  options: SelectOptions<A>,
  state: Picking,
  key: string,
): Prompt.Action<Picking, Array<A>> => {
  const count = options.choices.length
  const next = (change: Partial<Picking>): Prompt.Action<Picking, Array<A>> =>
    Action.NextFrame({ state: { ...state, ...change } })
  switch (key) {
    case 'up':
    case 'k':
      return next({ cursor: (state.cursor - 1 + count) % count })
    case 'down':
    case 'j':
      return next({ cursor: (state.cursor + 1) % count })
    case 'space':
    case ' ':
      return next({
        picked: state.picked.map((on, index) =>
          index === state.cursor ? !on : on,
        ),
      })
    case 'a':
      return next({
        picked: state.picked.map(() => !state.picked.every(Boolean)),
      })
    case 'return':
    case 'enter':
      return Action.Submit({
        value: options.choices
          .filter((_, index) => state.picked[index])
          .map((choice) => choice.value),
      })
    case 'escape':
      return Action.Submit({ value: [] })
    default:
      return Action.Beep()
  }
}

export const multiSelect = <A>(options: SelectOptions<A>) =>
  Prompt.run(
    Prompt.Custom<Picking, Array<A>>(
      {
        cursor: 0,
        picked: options.choices.map((choice) => choice.selected === true),
      },
      {
        render: (_, action) =>
          Effect.succeed(
            Action.$match(action, {
              Beep: () => '',
              NextFrame: ({ state }) =>
                `${ui.hideCursor}${pickerFrame(options, state).join('\n')}`,
              Submit: () => ui.showCursor,
            }),
          ),
        process: (input, state) =>
          Effect.succeed(pickerAction(options, state, input.key.name)),
        clear: (state) =>
          Effect.succeed(ui.clearLines(pickerFrame(options, state).length)),
      },
    ),
  )

export const confirm = (message: string, initial = true) =>
  Prompt.run(Prompt.Confirm({ message, initial, theme })).pipe(
    Effect.tap((value) => answered(message, value ? 'Yes' : 'No')),
  )

const answered = (message: string, value: string) =>
  Console.log(
    `${ui.clearLines(2)}${ui.INDENT}${ui.green('✔')} ${message}\n${ui.INDENT}${ui.INDENT}${ui.dim(value)}`,
  )

export const interactive = Effect.gen(function* () {
  const stdio = yield* Stdio.Stdio
  return (yield* stdio.stdinIsTerminal) && (yield* stdio.stdoutIsTerminal)
})

const keyAction = (key: string): Prompt.Action<boolean, boolean> => {
  if (key === 'y') return Action.Submit({ value: true })
  if (key === 'n' || key === 'escape') return Action.Submit({ value: false })
  return Action.Beep()
}

export const keypress = (frame: string) =>
  Prompt.Custom<boolean, boolean>(false, {
    render: (_, action) =>
      Effect.succeed(
        Action.$match(action, {
          Beep: () => '',
          NextFrame: () => frame,
          Submit: () => `${frame}\n`,
        }),
      ),
    process: (input) => Effect.succeed(keyAction(input.key.name)),
    clear: () => Effect.succeed(ui.clearLines(frame.split('\n').length)),
  })
