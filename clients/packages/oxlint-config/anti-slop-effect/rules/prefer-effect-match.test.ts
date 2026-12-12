import { RuleTester } from 'oxlint/plugins-dev'

import { preferEffectMatchRule } from './prefer-effect-match.ts'

new RuleTester().run('prefer-effect-match', preferEffectMatchRule, {
  valid: [
    'kind === "a" ? first : fallback;',
    'kind === "a" ? first : other === "b" ? second : fallback;',
    'condition ? first : otherCondition ? second : fallback;',
    // Loose and negated comparisons are not literal dispatch.
    'kind == null ? first : kind == "b" ? second : fallback;',
    '`a` !== kind ? first : `b` === kind ? second : fallback;',
  ],
  invalid: [
    {
      code: 'kind === "a" ? first : kind === "b" ? second : fallback;',
      errors: [{ messageId: 'preferMatch' }],
    },
    {
      code: '`a` === kind ? first : `b` === kind ? second : fallback;',
      errors: [{ messageId: 'preferMatch' }],
    },
  ],
})
