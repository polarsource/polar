import { defineRule, type ESTree } from '@oxlint/plugins'

import { collectEffectModuleNames } from '../shared/effect-modules.ts'
import { enclosingBroadEffectHandler } from '../shared/tagged-values.ts'

const isPredicateIsTagged = (node: ESTree.Node): boolean =>
  node.type === 'MemberExpression' &&
  !node.computed &&
  node.object.type === 'Identifier' &&
  node.object.name === 'Predicate' &&
  node.property.type === 'Identifier' &&
  node.property.name === 'isTagged'

const taggedSubject = (
  node: ESTree.CallExpression,
): ESTree.Node | undefined => {
  if (isPredicateIsTagged(node.callee) && node.arguments.length === 2) {
    return node.arguments[0]
  }
  if (
    node.callee.type === 'CallExpression' &&
    isPredicateIsTagged(node.callee.callee) &&
    node.callee.arguments.length === 1 &&
    node.arguments.length === 1
  ) {
    return node.arguments[0]
  }
  return undefined
}

const unwrapChain = (node: ESTree.Node): ESTree.Node =>
  node.type === 'ChainExpression' ? node.expression : node

const isReasonMember = (node: ESTree.Node): node is ESTree.MemberExpression =>
  node.type === 'MemberExpression' &&
  !node.computed &&
  node.property.type === 'Identifier' &&
  node.property.name === 'reason'

const isIdentifierNamed = (node: ESTree.Node, name: string): boolean =>
  node.type === 'Identifier' && node.name === name

export const preferTaggedErrorHandlingRule = defineRule({
  meta: {
    type: 'problem',
    docs: {
      description:
        'Use Effect tagged error handlers instead of `Predicate.isTagged` checks in a broad catch handler.',
    },
    messages: {
      taggedError:
        'Use Effect.catchTag or Effect.catchTags instead of checking the error with `Predicate.isTagged` in a broad Effect catch handler.',
      taggedReason:
        'Use Effect.catchReason or Effect.catchReasons instead of checking the error `reason` with `Predicate.isTagged` in a broad Effect catch handler.',
    },
  },
  create(context) {
    const names = collectEffectModuleNames(context.sourceCode.ast)
    return {
      CallExpression(node) {
        const tagged = taggedSubject(node)
        if (tagged === undefined) {
          return
        }
        const [parameter] =
          enclosingBroadEffectHandler(node, names)?.params ?? []
        if (parameter?.type !== 'Identifier') {
          return
        }
        const subject = unwrapChain(tagged)
        if (isIdentifierNamed(subject, parameter.name)) {
          context.report({ node, messageId: 'taggedError' })
        } else if (
          isReasonMember(subject) &&
          isIdentifierNamed(unwrapChain(subject.object), parameter.name)
        ) {
          context.report({ node, messageId: 'taggedReason' })
        }
      },
    }
  },
})
