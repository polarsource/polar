import { RuleTester } from 'oxlint/plugins-dev'

import { noManualTagComparisonRule } from './no-manual-tag-comparison.ts'

const imports = 'import { Effect } from "effect";\n'

new RuleTester().run('no-manual-tag-comparison', noManualTagComparisonRule, {
  valid: [
    'Predicate.isTagged("Ready")(value);',
    'Match.value(value).pipe(Match.tag("Ready", handleReady));',
    'if (value.status === "Ready") handleReady(value);',
    // Left to no-manual-effect-error-tag.
    `${imports}Effect.catch((error) => error._tag === "NotFound" ? recover : fail);`,
  ],
  invalid: [
    {
      code: 'value._tag === "Ready";',
      errors: [{ messageId: 'manualComparison' }],
    },
    {
      code: '"Ready" !== value["_tag"];',
      errors: [{ messageId: 'manualComparison' }],
    },
    {
      code: 'value?._tag === "Ready";',
      errors: [{ messageId: 'manualComparison' }],
    },
    {
      code: 'switch (value._tag) { case "Ready": handleReady(value); }',
      errors: [{ messageId: 'manualSwitch' }],
    },
    {
      code: `${imports}Effect.catch((error) => option._tag === "Some" ? recover : fail);`,
      errors: [{ messageId: 'manualComparison' }],
    },
  ],
})
