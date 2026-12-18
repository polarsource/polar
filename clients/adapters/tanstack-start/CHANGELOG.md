# @polar-sh/tanstack-start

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

- 7a14052: Move `@tanstack/react-start` from `dependencies` to `peerDependencies` so the adapter uses the app's installed TanStack Start version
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

### Patch Changes

- Updated dependencies [193578b]
  - @polar-sh/adapter-utils@1.0.0

## 0.4.7

### Patch Changes

- Updated dependencies [10d913c]
  - @polar-sh/adapter-utils@0.4.7

## 0.4.6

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

## 0.4.5

### Patch Changes

- cfbb6ed: Update @polar-sh/sdk to 0.46.4
- 0e8d982: Update @polar-sh/sdk to 0.46.2
- 3f2cce5: Update @polar-sh/sdk to 0.46.3
- Updated dependencies [0e8d982]
  - @polar-sh/adapter-utils@0.4.5

## 0.4.4

### Patch Changes

- 43ff4ac: Update @polar-sh/sdk to 0.46.0
- Updated dependencies [43ff4ac]
  - @polar-sh/adapter-utils@0.4.4

## 0.4.3

### Patch Changes

- 3906ed9: Bump @polar-sh/sdk
- Updated dependencies [3906ed9]
  - @polar-sh/adapter-utils@0.4.3

## 0.4.2

### Patch Changes

- c591126: Bump @polar-sh/sdk
- Updated dependencies [c591126]
  - @polar-sh/adapter-utils@0.4.2

## 0.4.1

### Patch Changes

- b658623: Upgrade dependencies
- Updated dependencies [b658623]
  - @polar-sh/adapter-utils@0.4.1

## 0.4.0

### Minor Changes

- 4512e82: Bump Polar SDK

### Patch Changes

- Updated dependencies [4512e82]
  - @polar-sh/adapter-utils@0.4.0

## 0.3.0

### Minor Changes

- 6c46bd1: feat: add seats param to checkout

## 0.2.0

### Minor Changes

- 1deb3b3: Update sdk to 0.40.2

### Patch Changes

- Updated dependencies [1deb3b3]
  - @polar-sh/adapter-utils@0.3.0

## 0.1.12

### Patch Changes

- 3250323: Update Polar SDK to 0.38.1
- Updated dependencies [3250323]
  - @polar-sh/adapter-utils@0.2.10

## 0.1.11

### Patch Changes

- a84c64c: Add support for returnUrl
- Updated dependencies [a84c64c]
  - @polar-sh/adapter-utils@0.2.9

## 0.1.10

### Patch Changes

- Updated dependencies [bcad48d]
  - @polar-sh/adapter-utils@0.2.8

## 0.1.9

### Patch Changes

- 3ef623b: Bump SDK version
- Updated dependencies [3ef623b]
  - @polar-sh/adapter-utils@0.2.7

## 0.1.8

### Patch Changes

- 377e07e: Add refund webhooks
- 54d368c: Bump SDK version
- Updated dependencies [377e07e]
- Updated dependencies [54d368c]
  - @polar-sh/adapter-utils@0.2.6

## 0.1.7

### Patch Changes

- 78a922c: Add refund webhooks
- Updated dependencies [78a922c]
- Updated dependencies [e98e50b]
  - @polar-sh/adapter-utils@0.2.5

## 0.1.6

### Patch Changes

- 39f4d39: Update Polar SDK version
- Updated dependencies [39f4d39]
  - @polar-sh/adapter-utils@0.2.4

## 0.1.5

### Patch Changes

- bdd7635: Bump SDK Dependency
- Updated dependencies [bdd7635]
  - @polar-sh/adapter-utils@0.2.3

## 0.1.4

### Patch Changes

- bf04d3a: Fix issue with SDK mistakenly resolving Zod v4
- Updated dependencies [bf04d3a]
  - @polar-sh/adapter-utils@0.2.2

## 0.1.3

### Patch Changes

- 1b25168: Add theme-support to Checkout configs

## 0.1.2

### Patch Changes

- 87de0c5: Bump Polar SDK
- Updated dependencies [87de0c5]
  - @polar-sh/adapter-utils@0.2.1

## 0.1.1

### Patch Changes

- 853c66d: init tanstack
