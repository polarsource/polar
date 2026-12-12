import { defineRule, type ESTree } from '@oxlint/plugins'

export const preferEffectMatchRule = defineRule({
  meta: {
    type: 'problem',
    docs: {
      description:
        'Use Match from Effect for chained literal ternaries over the same value.',
    },
    messages: {
      preferMatch:
        'Use Match from Effect instead of a chained literal ternary.',
    },
  },
  createOnce(context) {
    const isLiteral = (node: ESTree.Node): boolean =>
      node.type === 'Literal' ||
      (node.type === 'TemplateLiteral' && node.expressions.length === 0)

    const isStableReference = (node: ESTree.Node): boolean =>
      node.type === 'Identifier' ||
      node.type === 'ThisExpression' ||
      (node.type === 'MemberExpression' &&
        !node.computed &&
        isStableReference(node.object))

    const comparedValue = (node: ESTree.Expression): string | undefined => {
      if (node.type !== 'BinaryExpression' || node.operator !== '===') {
        return undefined
      }
      const discriminant = isLiteral(node.left)
        ? node.right
        : isLiteral(node.right)
          ? node.left
          : undefined
      if (discriminant === undefined || !isStableReference(discriminant)) {
        return undefined
      }
      return context.sourceCode.getText(discriminant)
    }

    return {
      ConditionalExpression(node) {
        const value = comparedValue(node.test)
        if (value === undefined) {
          return
        }
        const parent = node.parent
        if (
          parent?.type === 'ConditionalExpression' &&
          parent.alternate === node &&
          comparedValue(parent.test) === value
        ) {
          return
        }

        let alternate = node.alternate
        let literalChecks = 1
        while (alternate.type === 'ConditionalExpression') {
          if (comparedValue(alternate.test) !== value) {
            return
          }
          literalChecks += 1
          alternate = alternate.alternate
        }

        if (literalChecks > 1) {
          context.report({ node, messageId: 'preferMatch' })
        }
      },
    }
  },
})
