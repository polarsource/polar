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
    // Calls and computed access may not repeat a value, so Match would change behavior.
    'read() === "a" ? first : read() === "b" ? second : fallback;',
    'items[index] === "a" ? first : items[index] === "b" ? second : fallback;',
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
    {
      code: 'this.state.kind === "a" ? first : this.state.kind === "b" ? second : fallback;',
      errors: [{ messageId: 'preferMatch' }],
    },
    {
      code: 'condition ? (kind === "a" ? first : kind === "b" ? second : fallback) : other;',
      errors: [{ messageId: 'preferMatch' }],
    },
    {
      code: 'condition ? other : kind === "a" ? first : kind === "b" ? second : fallback;',
      errors: [{ messageId: 'preferMatch' }],
    },
    {
      code: 'mode === "x" ? (kind === "a" ? 1 : kind === "b" ? 2 : 3) : 4;',
      errors: [{ messageId: 'preferMatch' }],
    },
    {
      code: 'kind === "a" ? 1 : kind === "b" ? 2 : kind === "c" ? 3 : 4;',
      errors: [{ messageId: 'preferMatch' }],
    },
    {
      code: 'kind === "a" ? 1 : kind === "b" ? 2 : other === "c" ? 3 : 4;',
      errors: [{ messageId: 'preferMatch' }],
    },
  ],
})
