# Clients

Run from `clients/`: `pnpm lint` (oxlint, prints nothing when clean), `pnpm typecheck`,
`pnpm test`, `pnpm format:check`. Scope with `--filter web` (an unscoped `pnpm test`
saturates a 4-CPU box and causes spurious vitest timeouts; `packages/cli` tests need
`bun`). `pnpm install` also builds every package (~2.5 min cold).

## UI

- New UI uses Orbit: `Box` from `@polar-sh/orbit/Box` for layout and surfaces, `Text`,
  `Button`, `Grid`, `Alert`, … from `@polar-sh/orbit`. Style props take token names;
  the source of truth is `packages/orbit/src/utils/types.ts` (`BoxStyleProps`) and
  `packages/orbit/src/tokens/*.stylex.ts`. `Box` is `display: flex` by default.
- Tailwind is legacy: no new `<div className=…>` layout, raw colors, raw px or `dark:`
  variants. When editing a Tailwind component, migrate it rather than add to it. If a
  `BoxStyleProps` prop is missing, extend it instead of using `className`.
- Use `@polar-sh/ui` only where Orbit has no equivalent.

## React Compiler (`apps/web`, `apps/orbit`, and the packages they compile)

- No `useMemo` / `useCallback` / `React.memo` for performance; only when identity matters
  for correctness.
- Keep render pure: no `ref.current` reads, no mutation, no `Date.now()` /
  `Math.random()` whose value must change between renders.
- Don't `oxlint-disable` a `react/*` rule: it turns the compiler off for that component.

## Data and strings

- Server state goes through TanStack Query hooks; client state through Zustand.
- Add new strings only to `packages/i18n/src/locales/en.ts`; CI translates the rest.
- `packages/client/src/v1.ts` is generated and committed; regenerate with `pnpm generate`.

## E2E

`dev e2e setup` then `dev e2e run [--headed]`. Traces land in
`apps/web/e2e/artifacts/<test>/attempt-N/`.
