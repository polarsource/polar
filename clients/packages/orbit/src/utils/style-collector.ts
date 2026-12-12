import type * as stylex from '@stylexjs/stylex'
import type React from 'react'
import type { BreakpointKey } from '../tokens/value.stylex'
import { breakpoints } from '../tokens/value.stylex'
import type { PseudoState, ResponsiveValue } from './types'

const PSEUDO_SELECTOR_MAP: Record<PseudoState, string> = {
  hover: ':hover',
  focus: ':focus',
  active: ':active',
  focusVisible: ':focus-visible',
  focusWithin: ':focus-within',
}

function isPseudoState(key: string): key is PseudoState {
  return key in PSEUDO_SELECTOR_MAP
}

export function isResponsive<T>(
  value: ResponsiveValue<T>,
): value is Partial<Record<string, T>> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function toKebab(str: string): string {
  return str.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)
}

const DECLARATION_ORDER: readonly string[] = [
  'padding',
  'margin',
  'gap',
  'padding-inline',
  'margin-inline',
  'padding-block',
  'margin-block',
  'row-gap',
  'column-gap',
  'padding-top',
  'padding-right',
  'padding-bottom',
  'padding-left',
  'margin-top',
  'margin-right',
  'margin-bottom',
  'margin-left',
  'border-width',
  'border-style',
  'border-color',
  'border-radius',
  'border-top-left-radius',
  'border-top-right-radius',
  'border-bottom-left-radius',
  'border-bottom-right-radius',
  'border-top-width',
  'border-right-width',
  'border-bottom-width',
  'border-left-width',
  'overflow',
  'overflow-x',
  'overflow-y',
  'flex',
  'flex-direction',
  'flex-wrap',
  'flex-grow',
  'flex-shrink',
  'flex-basis',
  'inset',
  'top',
  'right',
  'bottom',
  'left',
]

function normalizedCssKey(key: string): string {
  return key.includes('-') ? key : toKebab(key)
}

function sortedDeclarationEntries(
  record: Record<string, string | number>,
): [string, string | number][] {
  return Object.entries(record).sort(([a], [b]) => {
    const ka = normalizedCssKey(a)
    const kb = normalizedCssKey(b)
    const ia = DECLARATION_ORDER.indexOf(ka)
    const ib = DECLARATION_ORDER.indexOf(kb)
    const pa = ia === -1 ? 10_000 : ia
    const pb = ib === -1 ? 10_000 : ib
    if (pa !== pb) return pa - pb
    return ka.localeCompare(kb)
  })
}

// oxlint-disable-next-line typescript/no-explicit-any
export type StyleMap = Readonly<Record<string, any>>

export type Declarations = Record<string, string | number>

export interface ResolvedStyles {
  stylexStyles: stylex.StyleXStyles[]
  inlineStyle: React.CSSProperties
  responsiveCSS: string | null
}

export function createStyleCollector() {
  const stylexStyles: stylex.StyleXStyles[] = []
  const inlineStyle: Declarations = {}
  const breakpointStyles: Record<number, Declarations> = {}
  const pseudoStyles: Record<string, Declarations> = {}

  // `base` maps to breakpoint 0: a scoped rule without a media query, so
  // higher breakpoints can still cascade over it (inline styles could not).
  function addConditional(key: string, declarations: Declarations) {
    if (key === 'base') {
      breakpointStyles[0] = { ...breakpointStyles[0], ...declarations }
    } else if (isPseudoState(key)) {
      const selector = PSEUDO_SELECTOR_MAP[key]
      pseudoStyles[selector] = { ...pseudoStyles[selector], ...declarations }
    } else {
      const bpPx = breakpoints[key as BreakpointKey]
      if (bpPx !== undefined) {
        breakpointStyles[bpPx] = { ...breakpointStyles[bpPx], ...declarations }
      }
    }
  }

  function addTokenProp<T extends string | number>(
    styleMap: StyleMap,
    cssProp: string,
    value: ResponsiveValue<T> | undefined,
    transform: (v: T) => string,
  ) {
    if (value === undefined) return

    if (isResponsive(value)) {
      for (const [key, v] of Object.entries(value)) {
        if (v === undefined) continue
        if (key === 'base') {
          const style = styleMap[v as string]
          if (style) stylexStyles.push(style)
        } else {
          addConditional(key, { [cssProp]: transform(v as T) })
        }
      }
    } else {
      const style = styleMap[value as string]
      if (style) stylexStyles.push(style)
    }
  }

  function addArbitraryProp<T>(
    cssProp: string,
    value: ResponsiveValue<T> | undefined,
    transform: (v: T) => string | number,
  ) {
    if (value === undefined) return

    if (isResponsive(value)) {
      for (const [key, v] of Object.entries(value)) {
        if (v === undefined) continue
        addConditional(key, { [cssProp]: transform(v as T) })
      }
    } else {
      inlineStyle[cssProp] = transform(value as T)
    }
  }

  // For props that expand to several declarations. Base values found in
  // `styleMap` use StyleX; anything else goes to the scoped stylesheet.
  function addDeclarationsProp<T extends string | number>(
    styleMap: StyleMap,
    value: ResponsiveValue<T> | undefined,
    toDeclarations: (v: T) => Declarations,
  ) {
    if (value === undefined) return

    const entries: [string, T | undefined][] = isResponsive(value)
      ? Object.entries(value)
      : [['base', value as T]]

    for (const [key, v] of entries) {
      if (v === undefined) continue
      const style = key === 'base' ? styleMap[v as string] : undefined
      if (style) stylexStyles.push(style)
      else addConditional(key, toDeclarations(v))
    }
  }

  function build(scopeClass: string): ResolvedStyles {
    const bpKeys = Object.keys(breakpointStyles)
      .map(Number)
      .sort((a, b) => a - b)
    const pseudoKeys = Object.keys(pseudoStyles)
    let responsiveCSS: string | null = null

    if (bpKeys.length > 0 || pseudoKeys.length > 0) {
      // StyleX uses :not(#\#) x3 for specificity (3,1,0). We use x4 to ensure
      // scoped overrides always win over the base StyleX atomic classes.
      const selector = `.${scopeClass}:not(#\\#):not(#\\#):not(#\\#):not(#\\#)`
      const parts: string[] = []

      for (const bp of bpKeys) {
        const entries = sortedDeclarationEntries(breakpointStyles[bp])
          .map(([k, v]) => `${normalizedCssKey(k)}: ${v}`)
          .join('; ')
        if (bp === 0) {
          parts.push(`${selector} { ${entries} }`)
        } else {
          parts.push(
            `@media (min-width: ${bp}px) { ${selector} { ${entries} } }`,
          )
        }
      }

      for (const pseudo of pseudoKeys) {
        const entries = sortedDeclarationEntries(pseudoStyles[pseudo])
          .map(([k, v]) => `${normalizedCssKey(k)}: ${v}`)
          .join('; ')
        parts.push(`${selector}${pseudo} { ${entries} }`)
      }

      responsiveCSS = parts.join(' ')
    }

    return {
      stylexStyles,
      inlineStyle: inlineStyle as React.CSSProperties,
      responsiveCSS,
    }
  }

  return { addTokenProp, addArbitraryProp, addDeclarationsProp, build }
}
