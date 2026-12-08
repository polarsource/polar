---
name: orbit-ui
description: Author or migrate frontend UI in clients/ with Polar's Orbit design system — the <Box /> primitive and its token props, responsive and pseudo-state values, Grid/GridItem, Text, Button, Alert and other Orbit primitives, and migrating legacy Tailwind. Use when writing or changing a React component, page or layout in apps/web, packages/checkout or packages/ui, or when the user asks how to style something with Orbit.
license: MIT
metadata:
  author: polar
  version: "1.0.0"
---

# Orbit UI (Polar)

Paths below are relative to `clients/`. When a prop or token is in doubt, read the source in
`packages/orbit/` rather than guessing.

## Rules

**All new UI must be authored with `<Box />` from `@polar-sh/orbit/Box`.**

`<div>` + Tailwind classes is **deprecated** for layout, spacing, color, borders, radius,
shadow, flex, grid, position, and other visual concerns. Box is a polymorphic, fully
type-safe primitive that consumes Orbit design tokens as first-class props — there is no
className guesswork, no light/dark mode boilerplate (tokens resolve automatically), and no
arbitrary values for things the design system already defines.

**Strict rules going forward:**

- New components: write Box. No `<div>` for visual containers.
- Touching an existing tailwind component: prefer migrating it to Box in the same change
  rather than adding more tailwind on top.
- Never use raw color hex/oklch, raw px spacing, or `dark:` variants — use the tokens.
- Never reach for `className` on Box for properties that have a typed Box prop (padding,
  background, radius, etc.). The typed prop wins.
- Use `<Text />` from `@polar-sh/orbit` for typography rather than tailwind text classes.
- Tailwind is only acceptable for: third-party component overrides where a className is the
  only API, one-off animations not yet expressible via Orbit, or temporary glue while
  migrating a legacy file.

## The `<Box />` Component

Box is the canonical layout/style primitive. It compiles your typed props into StyleX
styles + scoped CSS at build time. Tokens use the CSS `light-dark()` function to
auto-swap between light and dark mode, so you author one styling pass and dark mode
is free.

### `display` defaults to `flex`

Box defaults to `display: flex` for block-level elements (~90% of usage is flex), so a
bare `<Box>` is a flex row. Set `flexDirection`, `gap`, etc. directly without repeating
`display="flex"`. Inline elements (`as="span"`, `as="label"`) and `as="li"` keep their
native display so semantics aren't broken. Pass an explicit `display` (e.g.
`display="block"`, `display="grid"`) to override. In `apps/web`, the
`polar/no-redundant-box-display-flex` lint rule flags (and autofixes) a redundant
`display="flex"`.

```tsx
<Box flexDirection="column" gap="m">…</Box>   // already flex
<Box display="block">…</Box>                    // opt out of flex
```

### Importing

```tsx
import { Box } from '@polar-sh/orbit/Box'
```

`Box` is exposed as a deep import (`@polar-sh/orbit/Box`), not from the package root.

### Polymorphism via `as`

`as` picks a semantic element (`section`, `nav`, `ul`, `li`, `label`, `form`, …; the full list is
`BoxElement` in `packages/orbit/src/components/Box.tsx`). DOM props for that element are typed
and forwarded.

```tsx
<Box as="ul" flexDirection="column" rowGap="s">
  <Box as="li">Item</Box>
</Box>
```

### Tokens and props

Style props are camelCase CSS property names that take token **names**, not raw values. Spacing
props have short aliases (`p`, `px`, `py`, `m`, `mx`, `g`, …). Read the source rather than
guessing:

- Props and aliases: `packages/orbit/src/utils/types.ts` (`BoxStyleProps`)
- Primitive tokens: `packages/orbit/src/tokens/value.stylex.ts`
- Semantic colors (`background-card`, `text-secondary`, `border-primary`, …):
  `packages/orbit/src/tokens/semantics.stylex.ts`

The ones you'll use most: spacing `none` `xs` `s` `m` `l` `xl` `2xl`…`5xl` (4px steps up to
`l`, negatives `-xs`…`-5xl` for margins and offsets only); radius `none` `s` `m` `l` `xl`
`full`; shadow `none` `s` `m` `l` `xl`; breakpoints `sm` `md` `lg` `xl`. Pair
`transitionProperty`, `transitionDuration` and `ease` with pseudo-state values to animate.

### Responsive & Pseudo-state Values

Any style prop accepts an object keyed by `base` (mobile-first default), the breakpoint
keys (`sm`/`md`/`lg`/`xl`), and the pseudo-state keys (`hover`, `focus`, `active`,
`focusVisible`, `focusWithin`):

```tsx
<Box
  flexDirection={{ base: 'column', md: 'row' }}
  padding={{ base: 'l', lg: '2xl' }}
  gridTemplateColumns={{
    base: '1fr',
    md: 'repeat(2, 1fr)',
    xl: 'repeat(4, 1fr)',
  }}
  backgroundColor={{ base: 'background-card', hover: 'background-secondary' }}
  cursor={{ hover: 'pointer' }}
/>
```

Mix freely — `base` is the unconditional value, breakpoint keys are min-width media
queries, pseudo-state keys generate scoped pseudo-class rules.

### Common Recipes

**Vertical stack**:

```tsx
<Box flexDirection="column" rowGap="l">
  …
</Box>
```

**Horizontal row, centered, with gap**:

```tsx
<Box alignItems="center" columnGap="m">
  …
</Box>
```

**Card surface**:

```tsx
<Box
  borderRadius="l"
  backgroundColor="background-card"
  borderWidth={1}
  borderStyle="solid"
  borderColor="border-primary"
  padding="xl"
  flexDirection="column"
  rowGap="m"
>
  <Text variant="heading-xs" as="h3">
    Title
  </Text>
  <Text color="muted">Description</Text>
</Box>
```

**Interactive card (smooth hover)** — pseudo-state props animate instead of snapping when
you add a transition:

```tsx
<Box
  borderRadius="l"
  backgroundColor={{ base: 'background-card', hover: 'background-secondary' }}
  boxShadow={{ base: 's', hover: 'm' }}
  transform={{ hover: 'translateY(-2px)' }}
  transitionProperty="common"
  transitionDuration="fast"
  ease="decelerate"
  cursor={{ hover: 'pointer' }}
  padding="xl"
>
  …
</Box>
```

### `className` and `style` (escape hatches)

Box accepts `className` and `style` for things outside the design system (animation
keyframes, third-party utility classes, CSS Grid template areas, etc.). Don't use them to
re-implement what a typed prop already covers — that's the failure mode this primitive is
designed to prevent. If you find yourself reaching for `className="bg-…"` or
`className="p-…"`, you're using Box wrong.

### When the typed prop doesn't exist

Open `clients/packages/orbit/src/utils/types.ts` to confirm — most needs are covered. If a
genuinely missing CSS property comes up, prefer extending `BoxStyleProps` (with token
support where applicable) over a tailwind escape hatch. Flag this on the PR.

### `Grid`

`Grid` is a `Box` preset for CSS grid. It defaults to `display: grid` and re-exposes the
grid properties under short, Chakra-style prop names; every other Box prop (`gap`,
`padding`, color, responsive objects, …) is inherited.

```tsx
import { Grid } from '@polar-sh/orbit'

<Grid templateColumns="repeat(3, 1fr)" gap="m">
  …
</Grid>

// areas + responsive
<Grid
  templateAreas={{ base: '"head" "main"', md: '"head head" "nav main"' }}
  templateColumns={{ base: '1fr', md: '200px 1fr' }}
  gap="l"
/>
```

Prop names: `templateColumns`, `templateRows`, `templateAreas`, `autoFlow`, `autoRows`,
`autoColumns`, `column`, `row`, and `inline` (renders `inline-grid`).

Use `GridItem` for children that need to span or be placed explicitly:

```tsx
import { Grid, GridItem } from '@polar-sh/orbit'
;<Grid templateColumns="repeat(4, 1fr)" gap="m">
  <GridItem colSpan={2}>Spans two columns</GridItem>
  <GridItem colStart={3} colEnd={5} rowSpan={2}>
    Placed explicitly
  </GridItem>
  <GridItem area="sidebar">By template area</GridItem>
</Grid>
```

`GridItem` props: `colSpan`/`rowSpan` (number or `"auto"`), `colStart`/`colEnd`/`rowStart`/
`rowEnd`, and `area` — all responsive. Plus every Box prop.

### Other Orbit primitives

Use these instead of hand-rolled tailwind components:

```tsx
import { Text } from '@polar-sh/orbit' // typography (variant-driven)
import { Button, Grid } from '@polar-sh/orbit'
import { Avatar, SegmentedControl } from '@polar-sh/orbit'
import { Alert } from '@polar-sh/orbit' // callout (info/warning/danger/success)
import { ButtonGroup } from '@polar-sh/orbit' // one or two primary/ghost actions
```

`Alert` takes a `variant` (`info` | `warning` | `danger` | `success`, default `info`), a
`title`, and an optional `description`; the variant abstracts away the icon and its accent color.
It also accepts `loading` (swaps the icon for a spinner), `onDismiss` (renders a dismiss
button), and `actions` (one or two `ButtonGroup` CTAs, rendered bottom-right). `ButtonGroup`
takes an `actions` tuple of at most two `{ text, onClick, loading?, disabled? }` — the first
renders as the primary button, the second as a ghost button.

Prefer `Box` when you need full control; prefer the named primitive when one exists for
your use case (Text for any text node, Button for actions, Grid for grid layouts).

## Legacy Tailwind (deprecated)

These patterns exist throughout the codebase but **must not be used in new code**:

- `<div className="…">` for layout/spacing/color
- `dark:` variants — Orbit color tokens auto-resolve
- Hard-coded color names like `bg-blue-500`, `text-gray-500`, `dark:bg-polar-800`
- `rounded-xl`, `shadow-lg`, `p-4`, `gap-2` etc. — use Box props with tokens

When editing a legacy file, migrate the file (or the immediate component) to Box rather
than expanding the tailwind surface area.

## Imports

```tsx
// Orbit (preferred — design-system primitives)
import { Box } from '@polar-sh/orbit/Box'
import {
  Text,
  Button,
  Avatar,
  SegmentedControl,
  Input,
  TextArea,
} from '@polar-sh/orbit'
import { DataTable, Select } from '@polar-sh/orbit'

// Legacy @polar-sh/ui (use only when an Orbit equivalent doesn't exist)
import { Card } from '@polar-sh/ui/components/atoms/Card'
import { Banner } from '@polar-sh/ui/components/molecules/Banner'
```

## Common Patterns

### Loading States

```tsx
if (isLoading) {
  return (
    <Box
      height={128}
      borderRadius="m"
      backgroundColor="background-card"
      className="animate-pulse"
    />
  )
}
```

### Empty States

```tsx
if (!data?.length) {
  return (
    <Box
      flexDirection="column"
      alignItems="center"
      justifyContent="center"
      paddingVertical="3xl"
      rowGap="l"
      textAlign="center"
    >
      <Text color="muted">No items found</Text>
      <Button variant="secondary">Create First Item</Button>
    </Box>
  )
}
```

### Error Handling

```tsx
if (error) {
  return (
    <Box
      borderRadius="m"
      backgroundColor="background-warning"
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-warning"
      padding="l"
    >
      <Text>{error.message}</Text>
    </Box>
  )
}
```

## Reference Files

- Box component: `packages/orbit/src/components/Box.tsx`
- Box prop types: `packages/orbit/src/utils/types.ts`
- Design tokens (spacing, color, radius, shadow, breakpoints): `packages/orbit/src/tokens/value.stylex.ts` (primitives) and `packages/orbit/src/tokens/semantics.stylex.ts` (semantic colors)
- Orbit barrel exports: `packages/orbit/src/index.ts`
- Legacy Card: `packages/ui/src/components/atoms/Card.tsx`
- Global styles: `apps/web/src/styles/globals.css`
