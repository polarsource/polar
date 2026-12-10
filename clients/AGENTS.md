# Frontend Development Guide

Next.js web application with TypeScript, TanStack Query, and the Orbit design system.

## Quick Commands

All of these are root scripts, run from `clients/`:

```bash
pnpm dev          # Start dev server (http://127.0.0.1:3000)
pnpm build        # Production build
pnpm lint         # oxlint across the repo — prints nothing when clean
pnpm format:check # oxfmt --check, a CI gate; covers Markdown too. `pnpm exec oxfmt <file>` fixes
pnpm test         # turbo test across the workspace
pnpm typecheck    # turbo tsc across the workspace
pnpm generate     # Regenerate the API client (in packages/client)
```

Notes that save time:

- `pnpm install` also runs a full `turbo run build --filter='./packages/*'` via `prepare`, so a
  cold install is ~2.5 min rather than ~1 min. `turbo.json` makes `test` depend on `^build`,
  which is why that build has to happen before any package's tests can run.
- Scope with `--filter` — `pnpm test --filter web`, `pnpm typecheck --filter @polar-sh/orbit`.
  An unscoped `pnpm test` saturates a 4-CPU container and yields spurious 5s vitest timeouts.
- `pnpm test` includes `packages/cli`, whose tests require **bun**, plus `apps/app` (jest) and
  `adapters/nuxt` (builds a Nuxt fixture).
- Unit tests need neither a running backend nor `.env.local`; `apps/web/vitest.config.ts`
  injects the `NEXT_PUBLIC_*` values itself. Only `test:e2e` (Playwright) needs a live stack and `E2E_ORG_TOKEN`;
  `dev e2e setup` provides it, `dev e2e run` runs it from anywhere, `--headed` shows the browser.
  CI runs one worker: sandbox rate-limits anonymous traffic per IP (100 requests and 6 checkout
  confirmations a minute). The harness polls with the organization token, so give the E2E
  organization the `elevated` rate limit group in the backoffice; the browser's own confirmations
  stay anonymous, which is why the page object spaces them 10 s apart. Each test revokes its
  subscriptions and deletes its customer afterwards.
  Every attempt leaves screenshots, `browser.log` and a Playwright `trace.zip` under
  `apps/web/e2e/artifacts/<test>/attempt-N/`; open a trace with `pnpm exec playwright show-trace <zip>`.
- `pnpm generate` shells into the server's Python env to run `scripts.generate_openapi`, so it
  needs the import-blocking backend artifact — the email-renderer binary. You rarely need it:
  the generated `packages/client/src/v1.ts` is committed.

## Post-Feature Checklist

After finishing a feature, always run `pnpm lint` and check for any new errors or warnings introduced by your changes. Fix them before considering the feature complete.

## React Compiler

`apps/web` and `apps/orbit` build with the React Compiler (`reactCompiler: true` in
`next.config.mjs`), and the web vitest suite runs through it. `packages/orbit` is compiled as
part of the web bundle via `transpilePackages`; its npm build is not.

- Do not add `useMemo`, `useCallback` or `React.memo` for performance. The compiler memoizes
  components and hooks itself, and `react/preserve-manual-memoization` rejects manual memoization
  whose dependencies it cannot verify. Use them only when a stable identity is needed for
  correctness, such as an effect dependency or an external subscription.
- Keep render pure. No `ref.current` reads during render, no mutation of props or state, and no
  `new Date()`, `Date.now()` or `Math.random()` whose result must change on re-render: the compiler
  caches values until their inputs change, so these run once per mount. Put time-dependent values
  in state or an effect.
- react-hook-form: read values with `useWatch({ control, name })` and state with
  `useFormState({ control })`. Never call `watch()` or read `formState` in render; the
  `react/incompatible-library` and `polar/no-form-state-read` lint rules reject it. This applies in
  `packages/ui` too, since the web app compiles its source.
- An `oxlint-disable` of any `react/*` rule turns the compiler off for that whole component. Fix
  the code instead.
- `pnpm test` in `apps/web` and `packages/checkout` runs the suite uncompiled (with coverage) and
  then compiled. The compiled run is the regression guard for compiler behaviour.

## Project Structure

```
clients/
├── adapters/               # Published framework and authentication adapters
├── apps/
│   ├── web/                    # Main Next.js application
│   │   └── src/
│   │       ├── app/            # App Router pages
│   │       │   ├── (main)/     # Main layout (dashboard, org pages)
│   │       │   └── (public)/   # Public pages
│   │       └── hooks/          # React hooks
│   ├── app/                    # iOS and Android app (Expo/React Native)
│   └── orbit/                  # Orbit design system documentation and showcase
├── packages/
│   ├── ui/                     # Shared UI components
│   │   └── src/components/
│   │       ├── atoms/          # Legacy basic components (Card, Status, Tabs)
│   │       ├── molecules/      # Composite components (Banner)
│   │       └── ui/             # shadcn/ui base components
│   ├── client/                 # Generated API client
│   ├── checkout/               # Published checkout and payment method embeds
│   └── orbit/                  # Polar's design system containing components, design tokens, etc.
```

## UI Authoring Rule (READ FIRST)

**All new UI must be authored with `<Box />` from `@polar-sh/orbit/Box`** and the other Orbit
primitives (`Text`, `Button`, `Grid`, `Alert`, …). `<div>` + Tailwind is **deprecated** for
layout, spacing, color, borders, radius, shadow and other visual concerns: no raw colors or px
spacing, no `dark:` variants, no `className` for something a typed Box prop covers. When editing
a legacy Tailwind file, migrate it to Box rather than adding more Tailwind.

**Before writing or changing UI, load the `orbit-ui` skill** (`.agents/skills/orbit-ui/SKILL.md`).
It has the Box props and tokens, responsive and pseudo-state values, recipes, `Grid`, the other
Orbit primitives, imports, loading/empty/error patterns and reference files.

The exception is the checkout form in `apps/web/src/checkout`: its styling is tuned independently of
Orbit, so lint rejects Orbit imports there. Use its local components in `src/checkout/components/ui`.

## Data Fetching with TanStack Query

### Query Pattern

```tsx
import { useQuery } from '@tanstack/react-query'
import { api } from '@/utils/api'

const useProducts = (organizationId: string) => {
  return useQuery({
    queryKey: ['products', organizationId],
    queryFn: () => api.products.list({ organizationId }),
    enabled: !!organizationId,
  })
}

// In component
const { data: products, isLoading, error } = useProducts(orgId)
```

### Mutation Pattern

```tsx
import { useMutation, useQueryClient } from '@tanstack/react-query'

const useCreateProduct = () => {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (data: ProductCreate) => api.products.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products'] })
    },
  })
}
```

## State Management with Zustand

```tsx
import { create } from 'zustand'

interface AppState {
  sidebarOpen: boolean
  toggleSidebar: () => void
}

const useAppStore = create<AppState>((set) => ({
  sidebarOpen: true,
  toggleSidebar: () => set((state) => ({ sidebarOpen: !state.sidebarOpen })),
}))
```

## Form Handling

```tsx
import { useForm, useFormState } from 'react-hook-form'

const MyForm = () => {
  const form = useForm({
    defaultValues: { name: '', email: '' },
  })
  const { errors } = useFormState({ control: form.control })

  return (
    <form onSubmit={form.handleSubmit(onSubmit)}>
      <Input {...form.register('name')} />
      {errors.name && <Text color="danger">{errors.name.message}</Text>}
    </form>
  )
}
```

Read field values with `useWatch({ control, name })`, never `watch()`; see
[React Compiler](#react-compiler) for why.

## Internationalization (i18n)

Translation files live in `packages/i18n/src/locales/`. When adding new translatable strings, **only add them to `en.ts`**. Do not manually edit other locale files. A CI job automatically translates new English strings into all supported languages and commits the results to the branch. After pushing changes to `en.ts`, pull the branch once the CI translation job completes.

## Reference Files

- Orbit (Box, tokens, primitives): see the `orbit-ui` skill
- Global styles: `apps/web/src/styles/globals.css`
- Dashboard layout: `apps/web/src/app/(main)/dashboard/`
