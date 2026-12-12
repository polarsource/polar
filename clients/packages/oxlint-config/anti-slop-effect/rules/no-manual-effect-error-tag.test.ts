import { RuleTester } from 'oxlint/plugins-dev'

import { noManualEffectErrorTagRule } from './no-manual-effect-error-tag.ts'

const imports = 'import { Effect } from "effect";\n'

new RuleTester().run('no-manual-effect-error-tag', noManualEffectErrorTagRule, {
  valid: [
    'error._tag === "NotFound";',
    `${imports}Effect.catchTag("NotFound", recover);`,
    `${imports}Effect.catchTag("Wrapper", (error) => error.reason._tag === "Timeout" ? retry : fail);`,
    // A `_tag` check on something other than the handler's error.
    `${imports}Effect.catch((error) => option._tag === "Some" ? recover : fail);`,
    // Not Effect's module.
    'Effect.catch((error) => error._tag === "NotFound" ? recover : fail);',
  ],
  invalid: [
    {
      code: `${imports}Effect.catch((error) => error._tag === "NotFound" ? recover : fail);`,
      errors: [{ messageId: 'tag' }],
    },
    {
      code: `${imports}Effect.catchAll(function (error) { return error.reason._tag === "Timeout" ? retry : fail; });`,
      errors: [{ messageId: 'reason' }],
    },
    {
      code: `${imports}Effect.catchIf(predicate, (error) => { switch (error._tag) { case "NotFound": return recover; } });`,
      errors: [{ messageId: 'tag' }],
    },
    {
      code: `${imports}Effect.catch((error) => error?._tag === "NotFound" ? recover : fail);`,
      errors: [{ messageId: 'tag' }],
    },
    {
      code: `${imports}Effect.catch((error) => error.reason?._tag === "Timeout" ? retry : fail);`,
      errors: [{ messageId: 'reason' }],
    },
    {
      code: 'import { Effect as E } from "effect";\nE.catch((error) => error._tag === "NotFound" ? recover : fail);',
      errors: [{ messageId: 'tag' }],
    },
  ],
})
