import { defineRule } from '@oxlint/plugins'

import { collectEffectModuleNames } from '../shared/effect-modules.ts'
import {
  isHandlerErrorTag,
  tagMember,
  tagMemberFromComparison,
} from '../shared/tagged-values.ts'

export const noManualTagComparisonRule = defineRule({
  meta: {
    type: 'problem',
    docs: {
      description:
        'Use Effect Match or Predicate helpers instead of manually branching on `_tag`.',
    },
    messages: {
      manualComparison:
        'Use Match.tag/Match.tags for tagged-value branching, or Predicate.isTagged for a simple reusable predicate.',
      manualSwitch:
        'Use Match.value(value).pipe(Match.tag/Match.tags/Match.tagsExhaustive) or the tagged enum `$match` helper instead of switching on `_tag`.',
    },
  },
  create(context) {
    const names = collectEffectModuleNames(context.sourceCode.ast)
    return {
      BinaryExpression(node) {
        const member = tagMemberFromComparison(node)
        if (member === undefined || isHandlerErrorTag(member, node, names)) {
          return
        }
        context.report({ node, messageId: 'manualComparison' })
      },
      SwitchStatement(node) {
        const member = tagMember(node.discriminant)
        if (member === undefined || isHandlerErrorTag(member, node, names)) {
          return
        }
        context.report({ node, messageId: 'manualSwitch' })
      },
    }
  },
})
