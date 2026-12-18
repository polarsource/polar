import { RuleTester } from 'oxlint/plugins-dev'

import { preferTaggedErrorHandlingRule } from './prefer-tagged-error-handling.ts'

const imports = 'import { Effect } from "effect";\n'

new RuleTester().run(
  'prefer-tagged-error-handling',
  preferTaggedErrorHandlingRule,
  {
    valid: [
      'const isNotFound = Predicate.isTagged("NotFound");',
      'if (Predicate.isTagged(result, "Ready")) useReady(result);',
      `${imports}Effect.catchTag("NotFound", () => recover);`,
      `${imports}Effect.catchTag("Wrapper", (error) => Predicate.isTagged(error.reason, "Timeout") ? retry : fail);`,
      `${imports}Effect.catch((error) => Effect.fail(error));`,
      `${imports}Effect.catch((error) => items.filter((item) => Predicate.isTagged(item, "Ready")));`,
      `${imports}Effect.catch((error) => Predicate.isTagged(state, "Ready") ? a : b);`,
      `${imports}Effect.catch((error) => Predicate.isTagged(state.reason, "Ready") ? a : b);`,
    ],
    invalid: [
      {
        code: `${imports}Effect.catch((error) => Predicate.isTagged(error, "NotFound") ? recover : Effect.fail(error));`,
        errors: [{ messageId: 'taggedError' }],
      },
      {
        code: `${imports}Effect.catchAll(function (error) { return Predicate.isTagged("NotFound")(error) ? recover : fail; });`,
        errors: [{ messageId: 'taggedError' }],
      },
      {
        code: `${imports}Effect.catchIf((error) => Predicate.isTagged(error, "NotFound"), () => recover);`,
        errors: [{ messageId: 'taggedError' }],
      },
      {
        code: `${imports}Effect.catch((error) => Predicate.isTagged(error.reason, "Timeout") ? retry : fail);`,
        errors: [{ messageId: 'taggedReason' }],
      },
      {
        code: `${imports}Effect.catch((error) => Predicate.isTagged(error?.reason, "Timeout") ? retry : fail);`,
        errors: [{ messageId: 'taggedReason' }],
      },
    ],
  },
)
