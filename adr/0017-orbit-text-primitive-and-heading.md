# ADR-0017: Orbit Text is a typography primitive; headings use Heading

Text takes CSS-named, token-valued, responsive typography props and makes no semantic decisions; heading semantics and the heading type scale live in a separate Heading component.

**Status**: Accepted

**Area**: Frontend

**Date**: 2026-12-09

## Context

Text's `variant` bundled size, family, weight, line height, letter spacing, wrap, font features,
a fixed `md` size step and the default element into one name. Variant names mixed roles
(`body`, `caption`) with sizes (`heading-xs`), two variants inferred the same heading level,
call sites overrode `as` hundreds of times, none of it was responsive, and colors used their own
vocabulary instead of the text tokens Box takes. The loading skeleton and number formatting
added non-typography concerns, with Tailwind classes inside.

## Decision

Text is a primitive in the spirit of Box: `fontSize`, `fontWeight`, `lineHeight`, `fontFamily`,
`letterSpacing`, `color`, `textAlign`, `textWrap`, `fontVariantNumeric`, `textDecoration` and
`lineClamp`, each taking token or CSS values and each a `ResponsiveValue`, resolved by the same
machinery as Box. The element is `as` (default `p`) and is never inferred from size. Headings use
`<Heading level size>`, which owns the heading scale, the display family, the `md` step, balance
for the large sizes and the heading font features. Loading text uses `<Skeleton>`, and numbers
use `formatNumber`.

## Consequences

- Text and Box share one prop vocabulary: the same `ResponsiveValue` objects, the same color
  tokens, and the same scoped-stylesheet path for breakpoints and pseudo-states.
- The outline is explicit: `level` picks `h1`–`h6`, `size` picks the look, and text that only
  looks like a heading uses `<Heading as="p" size>` instead of a heading element.
- A bare `<Text>` keeps the old defaults (14px, line height 1.5, `text-primary`). Revisit this if
  inheriting from the parent becomes preferable; changing it touches every bare call site.
- Role names such as `caption` or `label` no longer exist; call sites spell out the props. A
  semantic component for a role is added only when the repetition justifies it.

## Alternatives considered

- **Keep `variant` and add escape-hatch props**: leaves the size/role ambiguity and the
  inferred element in place.
- **Semantic components for every role (`Caption`, `Label`, …)**: more API to maintain before
  the roles have settled; Heading is the one with real semantics.

## References

- `clients/packages/orbit/src/components/Text.tsx`, `Heading.tsx`, `Skeleton.tsx`,
  `src/primitives/TextRoot.tsx`, `src/utils/text-resolvers.ts`.
- Builds on [ADR-0004](0004-orbit-box-design-system.md).
