export type FlowGlyph = 'ring' | 'rings' | 'split' | 'pair' | 'dial' | 'arc'

export interface FlowNode {
  name: string
  value: string
  doing: string
  done: string
  glyph: FlowGlyph
  tone: 'white' | 'ink' | 'gray'
  /** Where it rests, in percent of the stage. */
  x: number
  y: number
  /** Seconds for one life, from arriving to leaving. */
  life: number
  /** How far into its life it starts, 0 to 1. */
  start: number
  /** Kept on a small screen, where there is room for fewer. */
  small?: boolean
}

export const NODES: FlowNode[] = [
  {
    name: 'Payment',
    small: true,
    value: '€49.00',
    doing: 'Authorizing',
    done: 'Captured',
    glyph: 'ring',
    tone: 'ink',
    x: 16,
    y: 30,
    life: 13,
    start: 0.3,
  },
  {
    name: 'Usage',
    value: '48,200 tokens',
    doing: 'Metering',
    done: 'Metered',
    glyph: 'rings',
    tone: 'white',
    x: 40,
    y: 20,
    life: 11,
    start: 0.55,
  },
  {
    name: 'Agent runs',
    small: true,
    value: '12,480',
    doing: 'Counting',
    done: 'Counted',
    glyph: 'dial',
    tone: 'gray',
    x: 34,
    y: 68,
    life: 15,
    start: 0.1,
  },
  {
    name: 'Invoice',
    small: true,
    value: '$383.63',
    doing: 'Drafting',
    done: 'Issued',
    glyph: 'split',
    tone: 'white',
    x: 60,
    y: 50,
    life: 12,
    start: 0.4,
  },
  {
    name: 'Tax',
    small: true,
    value: 'VAT, 21%',
    doing: 'Calculating',
    done: 'Filed',
    glyph: 'pair',
    tone: 'gray',
    x: 80,
    y: 17,
    life: 14,
    start: 0.7,
  },
  {
    name: 'Payout',
    value: '$4,210.00',
    doing: 'Sending',
    done: 'Paid',
    glyph: 'arc',
    tone: 'ink',
    x: 82,
    y: 72,
    life: 16,
    start: 0.2,
  },
]

/** Which nodes a line runs between. */
export const LINKS: [number, number][] = [
  [0, 1],
  [0, 2],
  [1, 3],
  [2, 3],
  [3, 4],
  [3, 5],
]

/** Seconds into the animation shown before it moves, and to those who ask for less motion. */
export const STILL = 6

const clamp = (value: number) => Math.min(1, Math.max(0, value))
const ease = (value: number) => value * value * (3 - 2 * value)

export interface FlowState {
  x: number
  y: number
  shown: number
  progress: number
}

/** Where a node is, how visible it is and how far along its work is, at a given second. */
export const nodeAt = (
  node: FlowNode,
  index: number,
  seconds: number,
): FlowState => {
  const life = (seconds / node.life + node.start) % 1
  return {
    x: node.x + 3 * Math.sin(seconds * 0.23 + index * 1.7),
    y: node.y + 4 * Math.cos(seconds * 0.19 + index * 2.3),
    shown: ease(clamp(life / 0.06)) * ease(clamp((1 - life) / 0.08)),
    progress: clamp((life - 0.06) / 0.38),
  }
}

/** How much of a line is drawn: it follows the work at its start, and leaves with either end. */
export const linkAt = (from: FlowState, to: FlowState) =>
  ease(clamp(from.progress * 1.6)) * Math.min(from.shown, to.shown)
