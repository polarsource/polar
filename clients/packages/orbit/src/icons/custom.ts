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

// Lucide 1 dropped brand icons; this is the mark from lucide-react 0.577 (ISC).
export const Github = createLucideIcon('github', [
  [
    'path',
    {
      d: 'M15 22v-4a4.8 4.8 0 0 0-1-3.5c3 0 6-2 6-5.5.08-1.25-.27-2.48-1-3.5.28-1.15.28-2.35 0-3.5 0 0-1 0-3 1.5-2.64-.5-5.36-.5-8 0C6 2 5 2 5 2c-.3 1.15-.3 2.35 0 3.5A5.403 5.403 0 0 0 4 9c0 3.5 3 5.5 6 5.5-.39.49-.68 1.05-.85 1.65-.17.6-.22 1.23-.15 1.85v4',
      key: 'tonef',
    },
  ],
  ['path', { d: 'M9 18c-4.51 2-5-2-7-2', key: '9comsn' }],
])
