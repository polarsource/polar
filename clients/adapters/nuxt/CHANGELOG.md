# @polar-sh/nuxt

## 1.2.1

### Patch Changes

- 89fe7be: Update `@polar-sh/sdk` to version 1.9.0.
- Updated dependencies [89fe7be]
  - @polar-sh/adapter-utils@1.2.1

## 1.2.0

### Minor Changes

- 98f954f: `CustomerPortal` takes `getMemberId` and `getExternalMemberId`, to open the portal of a team customer for one of its members.

### Patch Changes

- Updated dependencies [98f954f]
  - @polar-sh/adapter-utils@1.2.0

## 1.1.2

### Patch Changes

- d77f469: Update `@polar-sh/sdk` to version 1.4.0.
- 77e5b4c: Update `@polar-sh/sdk` to version 1.6.0.
- Updated dependencies [d77f469]
- Updated dependencies [77e5b4c]
  - @polar-sh/adapter-utils@1.1.2

## 1.1.1

### Patch Changes

- b5ead87: Update `@polar-sh/sdk` to version 1.1.0.
- 2f927d4: Update `@polar-sh/sdk` to version 1.3.1.
- Updated dependencies [b5ead87]
- Updated dependencies [2f927d4]
  - @polar-sh/adapter-utils@1.1.1

## 1.1.0

### Minor Changes

- e381ab0: Send the customer IP address when creating a checkout so Polar can show the visitor's local currency. When the `customer_ip_address` query param is not passed, the checkout route uses the first valid IP from the `x-forwarded-for`, `x-real-ip` and `cf-connecting-ip` headers. Use the new `customerIpAddress` option to resolve it yourself, or set it to `false` to stop sending it.

### Patch Changes

- Updated dependencies [e381ab0]
  - @polar-sh/adapter-utils@1.1.0

## 1.0.1

### Patch Changes

- 4e582f4: Update `@polar-sh/sdk` to version 1.0.2.
- Updated dependencies [4e582f4]
  - @polar-sh/adapter-utils@1.0.1

## 1.0.0

### Major Changes

- 332b802: Migrate to the new Polar SDK (`@polar-sh/sdk/2026-10`) and use standalone SDK functions so application bundles include only the API operations used by each adapter.

### Minor Changes

- de3c006: Support `discount_code` in checkout requests, applying the code before redirecting or opening an embedded checkout. Discount codes must be enabled, and an explicit `discount_id` takes precedence.
- 8f18833: Target Nuxt 4, now that Nuxt 3 reached end-of-life on July 31, 2026. Upgrades `@nuxt/kit` to 4, `@nuxt/module-builder` to 1, `@nuxt/devtools` to 3, `@nuxt/test-utils` to 4.3, `vue-tsc` to 3 and `zod` to 4. The package now ships ESM only (`dist/module.mjs`, types in `dist/types.d.mts`); the CommonJS `require` entry, which Nuxt does not use, is removed.

### Patch Changes

- Updated dependencies [193578b]
  - @polar-sh/adapter-utils@1.0.0

## 0.5.8

### Patch Changes

- Updated dependencies [10d913c]
  - @polar-sh/adapter-utils@0.4.7

## 0.5.7

### Patch Changes

- 9b0cf46: Update @polar-sh/sdk to 0.46.5
- fbb9c4c: Update @polar-sh/sdk to 0.46.7
- a89b1ee: Update @polar-sh/sdk to 0.47.0
- 19b0f48: Update @polar-sh/sdk to 0.46.6
- Updated dependencies [9b0cf46]
- Updated dependencies [fbb9c4c]
- Updated dependencies [a89b1ee]
- Updated dependencies [19b0f48]
  - @polar-sh/adapter-utils@0.4.6

## 0.5.6

### Patch Changes

- cfbb6ed: Update @polar-sh/sdk to 0.46.4
- 0e8d982: Update @polar-sh/sdk to 0.46.2
- 3f2cce5: Update @polar-sh/sdk to 0.46.3
- Updated dependencies [0e8d982]
  - @polar-sh/adapter-utils@0.4.5

## 0.5.5

### Patch Changes

- 43ff4ac: Update @polar-sh/sdk to 0.46.0
- Updated dependencies [43ff4ac]
  - @polar-sh/adapter-utils@0.4.4

## 0.5.4

### Patch Changes

- d163f2e: Fix webhook signature verification failing on parsed + re-serialized webhook bodies

## 0.5.3

### Patch Changes

- 3906ed9: Bump @polar-sh/sdk
- Updated dependencies [3906ed9]
  - @polar-sh/adapter-utils@0.4.3

## 0.5.2

### Patch Changes

- c591126: Bump @polar-sh/sdk
- Updated dependencies [c591126]
  - @polar-sh/adapter-utils@0.4.2

## 0.5.1

### Patch Changes

- b658623: Upgrade dependencies
- Updated dependencies [b658623]
  - @polar-sh/adapter-utils@0.4.1

## 0.5.0

### Minor Changes

- 4512e82: Bump Polar SDK

### Patch Changes

- Updated dependencies [4512e82]
  - @polar-sh/adapter-utils@0.4.0

## 0.4.0

### Minor Changes

- 1deb3b3: Update sdk to 0.40.2

### Patch Changes

- Updated dependencies [1deb3b3]
  - @polar-sh/adapter-utils@0.3.0

## 0.3.13

### Patch Changes

- 3250323: Update Polar SDK to 0.38.1
- Updated dependencies [3250323]
  - @polar-sh/adapter-utils@0.2.10

## 0.3.12

### Patch Changes

- a84c64c: Add support for returnUrl
- Updated dependencies [a84c64c]
  - @polar-sh/adapter-utils@0.2.9

## 0.3.11

### Patch Changes

- Updated dependencies [bcad48d]
  - @polar-sh/adapter-utils@0.2.8

## 0.3.10

### Patch Changes

- 3ef623b: Bump SDK version
- Updated dependencies [3ef623b]
  - @polar-sh/adapter-utils@0.2.7

## 0.3.9

### Patch Changes

- 377e07e: Add refund webhooks
- 54d368c: Bump SDK version
- Updated dependencies [377e07e]
- Updated dependencies [54d368c]
  - @polar-sh/adapter-utils@0.2.6

## 0.3.8

### Patch Changes

- 78a922c: Add refund webhooks
- Updated dependencies [78a922c]
- Updated dependencies [e98e50b]
  - @polar-sh/adapter-utils@0.2.5

## 0.3.7

### Patch Changes

- 39f4d39: Update Polar SDK version
- Updated dependencies [39f4d39]
  - @polar-sh/adapter-utils@0.2.4

## 0.3.6

### Patch Changes

- bdd7635: Bump SDK Dependency
- Updated dependencies [bdd7635]
  - @polar-sh/adapter-utils@0.2.3

## 0.3.5

### Patch Changes

- 2085ba9: fix imports

## 0.3.4

### Patch Changes

- bf04d3a: Fix issue with SDK mistakenly resolving Zod v4
- Updated dependencies [bf04d3a]
  - @polar-sh/adapter-utils@0.2.2

## 0.3.3

### Patch Changes

- 1b25168: Add theme-support to Checkout configs

## 0.3.2

### Patch Changes

- 87de0c5: Bump Polar SDK
- Updated dependencies [87de0c5]
  - @polar-sh/adapter-utils@0.2.1

## 0.3.1

### Patch Changes

- ea09a2e: fix products as param

## 0.3.0

### Minor Changes

- 70362f0: ## Breaking changes

  Checkout endpoints no longer support `productId` and `productPriceId` parameter to pass the product. Use `products` instead.

  ## Added

  Checkout endpoints now support the `products` parameter. You can repeat it to pass several products to the Checkout session.

### Patch Changes

- Updated dependencies [70362f0]
  - @polar-sh/adapter-utils@0.2.0

## 0.2.5

### Patch Changes

- ff2ce69: Add new order webhook support
- Updated dependencies [ff2ce69]
  - @polar-sh/adapter-utils@0.1.15

## 0.2.4

### Patch Changes

- 37be31a: Improve error messaging

## 0.2.3

### Patch Changes

- c9daadf: Bump SDK version
- Updated dependencies [c9daadf]
  - @polar-sh/adapter-utils@0.1.14

## 0.2.2

### Patch Changes

- 0f1ca22: Add customer state support
- Updated dependencies [0f1ca22]
  - @polar-sh/adapter-utils@0.1.13

## 0.2.1

### Patch Changes

- 9391943: Init Nuxt module package

## 0.1.20

### Patch Changes

- Updated dependencies [be7db19]
  - @polar-sh/adapter-utils@0.1.12

## 0.1.19

### Patch Changes

- Updated dependencies [f798821]
  - @polar-sh/adapter-utils@0.1.11

## 0.1.18

### Patch Changes

- Updated dependencies [7922261]
- Updated dependencies [e7a7352]
  - @polar-sh/adapter-utils@0.1.10

## 0.1.17

### Patch Changes

- 845f91d: Upgrade SDK usage
- Updated dependencies [845f91d]
  - @polar-sh/adapter-utils@0.1.9

## 0.1.16

### Patch Changes

- 9dd847d: Bump Polar SDK
- Updated dependencies [9dd847d]
  - @polar-sh/adapter-utils@0.1.8

## 0.1.15

### Patch Changes

- 1d6d075: decode the URI properly
- Updated dependencies [1d6d075]
  - @polar-sh/adapter-utils@0.1.7

## 0.1.14

### Patch Changes

- b002bc1: export types
- Updated dependencies [b002bc1]
  - @polar-sh/adapter-utils@0.1.6

## 0.1.13

### Patch Changes

- 350a4e8: Export entitlement utils
- Updated dependencies [350a4e8]
  - @polar-sh/adapter-utils@0.1.5

## 0.1.12

### Patch Changes

- 2ec8d0d: implement entitlements
- 2a78d47: init nuxt
- Updated dependencies [2ec8d0d]
  - @polar-sh/adapter-utils@0.1.4

## 0.1.11

### Patch Changes

- f732797: Exports Entitlement class
- Updated dependencies [f732797]
  - @polar-sh/adapter-utils@0.1.3

## 0.1.10

### Patch Changes

- 4038228: make sure to pass either price or product in checkout
- Updated dependencies [4038228]
  - @polar-sh/adapter-utils@0.1.2

## 0.1.9

### Patch Changes

- 2746035: Add productPriceId param capability

## 0.1.8

### Patch Changes

- 8cdbaca: remove private field

## 0.1.7

### Patch Changes

- 91abcc4: init nuxt

## 0.1.6

### Patch Changes

- aa6b311: init adapter-utils
- abd0e90: fix utils
- aa6b311: resolve core from workspace
- Updated dependencies [aa6b311]
- Updated dependencies [abd0e90]
- Updated dependencies [aa6b311]
  - @polar-sh/adapter-utils@0.1.1

## 0.1.5

### Patch Changes

- 234ba51: resolve core from workspace
- Updated dependencies [49d21c1]
- Updated dependencies [234ba51]
  - @polar-sh/adapter-core@0.1.5

## 0.1.4

### Patch Changes

- 98a1bf9: add core dependency
- Updated dependencies [98a1bf9]
  - @polar-sh/adapter-utils@0.1.3

## 0.1.3

### Patch Changes

- Updated dependencies [4abbedc]
  - @polar-sh/adapter-utils@0.1.2

## 0.1.2

### Patch Changes

- 46ad781: Await webhook handlers
- Updated dependencies [46ad781]
  - @polar-sh/adapter-utils@0.1.1

## 0.1.1

### Patch Changes

- dda069d: Add granular webhook handlers
