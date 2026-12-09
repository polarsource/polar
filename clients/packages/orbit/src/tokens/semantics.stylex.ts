// ─── Semantic Tokens (Tier 2 — Decisions) ─────────────────────────────────────
// Intent-named tokens that resolve to Tier 1 primitives from value.stylex.ts.
// The defining trait of this tier: every value REFERENCES a primitive rather
// than holding a literal, here the `light-dark()` color pairs.
//
// NOTE: Updating these requires a cache removal (rm -rf clients/apps/web/.next)
// and restarting the dev server.
// ──────────────────────────────────────────────────────────────────────────────

import * as stylex from '@stylexjs/stylex'

import { palette } from './value.stylex'

// ─── Colors ───────────────────────────────────────────────────────────────────
// Set with https://stylexjs.com/docs/learn/recipes/light-dark-themes/
// ──────────────────────────────────────────────────────────────────────────────

export const backgroundColors = stylex.defineVars({
  'background-primary': `light-dark(${palette.white}, ${palette.polar950})`,
  'background-secondary': `light-dark(${palette.gray50}, ${palette.polar900})`,
  'background-card': `light-dark(${palette.gray100}, ${palette.polar800})`,
  'background-inverse': `light-dark(${palette.gray900}, ${palette.white})`,
  'background-accent': `light-dark(${palette.indigo50}, ${palette.indigo950})`,
  'background-warning': `light-dark(${palette.amber50}, ${palette.amber950})`,
  'background-success': `light-dark(${palette.emerald50}, ${palette.emerald950})`,
  'background-danger': `light-dark(${palette.red50}, ${palette.red950})`,
} as const)

export const textColors = stylex.defineVars({
  'text-primary': `light-dark(${palette.black}, ${palette.white})`,
  'text-secondary': `light-dark(${palette.gray500}, ${palette.polar400})`,
  'text-tertiary': `light-dark(${palette.gray400}, ${palette.polar500})`,
  'text-disabled': `light-dark(${palette.gray300}, ${palette.polar600})`,
  'text-success': `light-dark(${palette.emerald500}, ${palette.emerald500})`,
  'text-danger': `light-dark(${palette.red500}, ${palette.red500})`,
  'text-warning': `light-dark(${palette.amber500}, ${palette.amber500})`,
  'text-accent': `light-dark(${palette.indigo500}, ${palette.indigo500})`,
  'text-inverse': `light-dark(${palette.white}, ${palette.black})`,
} as const)

export const borderColors = stylex.defineVars({
  'border-primary': `light-dark(${palette.gray200}, ${palette.polar700})`,
  'border-secondary': `light-dark(${palette.gray100}, ${palette.polar800})`,
  'border-warning': `light-dark(${palette.amber300}, ${palette.amber700})`,
} as const)

// ─── Types ────────────────────────────────────────────────────────────────────

type StyleXTokenKeys<T> = Exclude<
  keyof T,
  '__opaqueId' | '__tokens' | symbol | 'toString' | 'valueOf' | 'description'
>

export type BackgroundColorToken = StyleXTokenKeys<typeof backgroundColors>
export type TextColorToken = StyleXTokenKeys<typeof textColors>
export type BorderColorToken = StyleXTokenKeys<typeof borderColors>
export type ColorToken =
  | BackgroundColorToken
  | TextColorToken
  | BorderColorToken
