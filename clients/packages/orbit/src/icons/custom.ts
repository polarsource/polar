import { createLucideIcon } from 'lucide-react'

// The top layer of Layers2, centered, for something that comes once beside
// something that comes again.
export const Layer = createLucideIcon('layer', [
  [
    'path',
    {
      d: 'M13 17.74a2 2 0 0 1-2 0L2.5 12.87a1 1 0 0 1 0-1.74L11 6.26a2 2 0 0 1 2 0l8.5 4.87a1 1 0 0 1 0 1.74z',
      key: 'layer',
    },
  ],
])

// Material's Short Text drawn as Lucide strokes: a line and a shorter one, for
// an event in a log.
export const ShortText = createLucideIcon('short-text', [
  ['path', { d: 'M4 10h16', key: 'long' }],
  ['path', { d: 'M4 14h10', key: 'short' }],
])
