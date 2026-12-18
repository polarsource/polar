# @polar-sh/checkout

## 0.6.2

### Patch Changes

- 23ff6db: Pass checkout payment method types to Stripe Elements as `allowedPaymentMethodTypes`. Requires `@stripe/stripe-js` 7.7.0 or later.
- 7a839c5: Show disambiguated currency symbols for non-USD dollar currencies, e.g. `COP 760,000` and `CA$12` instead of `$`.

## 0.6.1

### Patch Changes

- 649b647: Bundle lucide-react 1.

## 0.6.0

### Minor Changes

- 44c022b: The checkout form can expose WebMCP tools to AI agents through the opt-in `webMCP` prop.

### Patch Changes

- 873039e: The checkout form reads the billing country, discount code and tax ID through `useWatch` and its errors through `useFormState`, so it stays reactive when bundled with the React Compiler.

## 0.5.0

### Minor Changes

- 609943e: Remove legacy recurring price support. `isLegacyRecurringProductPrice` is gone from `@polar-sh/checkout/guards`: every product now carries its own `recurring_interval`, and the product switcher shows one option per product.
- 1ed6d86: Remove `product_price_id` from `ProductCheckoutPublic`, following its removal from API version 2027-01.

## 0.4.4

### Patch Changes

- b7efd0b: Fix browser builds that import `@polar-sh/checkout/components`, hooks, providers, or guards. 0.4.3 shipped a `node:module` helper in those entries, which esbuild and webpack cannot resolve and which throws in the browser under Vite.

## 0.4.3

### Patch Changes

- c063d7a: Fix the embedded checkout showing a solid dark box instead of a transparent overlay when the Checkout Link already carries `?theme=dark` and no `theme` option is passed. The iframe now takes its color scheme, and the loader its colors, from the theme on the final checkout URL, the same value the embedded page uses.

## 0.4.2

### Patch Changes

- 4e75d95: Fix the embedded checkout and payment method showing a solid white or black box instead of a transparent overlay on some host pages.

  Browsers only draw an iframe transparent when the iframe element and the page inside it use the same `color-scheme`. The SDK set `color-scheme: normal` on the iframe, which takes the host page's `<meta name="color-scheme">`, so the result depended on the host: a host declaring `dark` broke in every OS mode, and one declaring `light dark` broke whenever the OS was in dark mode.

  The iframe now uses the embed's `theme` — `color-scheme: dark` for `theme: 'dark'`, `color-scheme: light` otherwise — and the embedded page declares the same value, so the overlay stays transparent on every host page. Browser-drawn parts such as scrollbars and autofill now follow the theme too.

  **Upgrade required for `theme: 'dark'`.** Older SDK versions don't set a matching color scheme, so with the dark theme they show a solid dark box on host pages without a color-scheme meta tag. Update `@polar-sh/checkout` to fix it; the embed script loaded from jsDelivr with `@latest` picks up the fix on its own.

## 0.4.1

### Patch Changes

- 0a573c3: Prevent smooth-scroll libraries (Lenis) on the embedding page from scrolling behind the checkout overlay

## 0.4.0

### Minor Changes

- 080f5e4: Make checkout more compact in embedded mode

## 0.3.0

### Minor Changes

- b9975a9: Adds an embedded payment method to @polar-sh/checkout. With a modal SDK (PolarEmbedPaymentMethod.create()) and React component (<PolarPaymentMethod />) for attaching a card to a customer/member. The CDN embed.global.js now bundles both checkout and payment-method auto-init in a single script.
- 9b59a1d: Add payment method flow to the SDK

### Patch Changes

- 9b18ea2: Simplify the payment method embed API with a single sessionToken prop/parameter
- 858523d: Add inline/modal options, and fix redirect URL's

## 0.3.0-beta.3

### Minor Changes

- 9b59a1d: Add payment method flow to the SDK

## 0.3.0-beta.2

### Patch Changes

- 858523d: Add inline/modal options, and fix redirect URL's

## 0.3.0-beta.1

### Patch Changes

- 9b18ea2: Simplify the payment method embed API with a single sessionToken prop/parameter

## 0.3.0-beta.0

### Minor Changes

- b9975a9: Adds an embedded payment method to @polar-sh/checkout. With a modal SDK (PolarEmbedPaymentMethod.create()) and React component (<PolarPaymentMethod />) for attaching a card to a customer/member. The CDN embed.global.js now bundles both checkout and payment-method auto-init in a single script.

## 0.2.1

### Patch Changes

- 08dd235: `event.preventDefault()` stopped working on the checkout events (like `success`). This is now fixed.

## 0.2.0

### Minor Changes

- f8bc897: Add onLoaded option on `PolarEmbedCheckout.create` to wire a loaded event listener, ensuring it's always executed, even if the checkout loads very quickly.

  **Breaking change**

  The theme should now be passed in an object when calling `PolarEmbedCheckout.create`:

  ```ts
  PolarEmbedCheckout.create("__CHECKOUT_LINK__", { theme: "dark" });
  ```

## 0.1.15

### Patch Changes

- d283219: Fix event handler accumulation when creating multiple EmbedCheckout instances by properly removing window message listeners on close

## 0.1.14

### Patch Changes

- d9a45ea: Bump dependencies and setup trusted publishing
- 258bdb1: Dependency upgrades, including React 19 peer dependency support
- Updated dependencies [258bdb1]
  - @polar-sh/ui@0.1.2

## 0.1.13

### Patch Changes

- f22a0d1: Update Polar SDK

## 0.1.12

### Patch Changes

- 4d49e8f: Fix console error when the iframe is already closed

## 0.1.11

### Patch Changes

- 664460e: Tweak allow policy on iframe

## 0.1.10

### Patch Changes

- 15e0267: Allow React 19 as a peer dependency

## 0.1.9

### Patch Changes

- de906a0: Handle case where the checkout element might have nested elements triggering the click event

## 0.1.8

### Patch Changes

- d623321: Add permissions policy to the iframe for better compatibility with wallet payment methods

## 0.1.7

### Patch Changes

- 2811f8a: Prevent embed to be closed while checkout is processing payment

## 0.1.6

### Patch Changes

- 8c2db45: Darken iframe backdrop

## 0.1.5

### Patch Changes

- fabadac: Tweak authorized origins variable name

## 0.1.4

### Patch Changes

- 6421c8d: - Fix backdrop not correctly rendered with forced dark schemes
  - Improve internals for events handling

## 0.1.3

### Patch Changes

- e67a4cb: Implement security mechanism to avoid XSS vulnerabilities
- 4bb3bb3: prevent `init()` from wiring the click event listener several times

## 0.1.2

### Patch Changes

- ef574b4: - Prevent background page from scrolling while checkout is shown
  - Tweak backdrop and loader
  - Add a method to run initialization logic manually

## 0.1.1

### Patch Changes

- 7ccc8a8: Bump to make CI and tagging back on track

## 0.1.0

### Minor Changes

- d2ec431: Initial release

## 0.1.0

### Minor Changes

- Initial release of @polar-sh/checkout
