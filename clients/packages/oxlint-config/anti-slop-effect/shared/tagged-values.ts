import type { ESTree } from '@oxlint/plugins'

import { moduleCallName, type EffectModuleNames } from './effect-modules.ts'

const equalityOperators = new Set(['==', '===', '!=', '!=='])
const broadEffectCatchMethods = new Set(['catch', 'catchAll', 'catchIf'])

export const isStringLiteral = (
  node: ESTree.Node | null | undefined,
): node is ESTree.StringLiteral =>
  node?.type === 'Literal' && typeof node.value === 'string'

const unwrapChain = (
  node: ESTree.Node | null | undefined,
): ESTree.Node | null | undefined =>
  node?.type === 'ChainExpression' ? node.expression : node

export const tagMember = (
  node: ESTree.Node | null | undefined,
): ESTree.MemberExpression | undefined => {
  const member = unwrapChain(node)
  return isTagMember(member) ? member : undefined
}

const isTagMember = (
  node: ESTree.Node | null | undefined,
): node is ESTree.MemberExpression =>
  node?.type === 'MemberExpression' &&
  ((!node.computed &&
    node.property.type === 'Identifier' &&
    node.property.name === '_tag') ||
    (node.computed &&
      isStringLiteral(node.property) &&
      node.property.value === '_tag'))

export const tagMemberFromComparison = (
  node: ESTree.BinaryExpression,
): ESTree.MemberExpression | undefined => {
  if (!equalityOperators.has(node.operator)) {
    return undefined
  }
  if (isStringLiteral(node.right)) {
    return tagMember(node.left)
  }
  if (isStringLiteral(node.left)) {
    return tagMember(node.right)
  }
  return undefined
}

const isBroadEffectCatchCall = (
  node: ESTree.Node | null | undefined,
  names: EffectModuleNames,
): node is ESTree.CallExpression =>
  broadEffectCatchMethods.has(moduleCallName(node, names, 'Effect') ?? '')

type Handler = ESTree.ArrowFunctionExpression | ESTree.Function

/** The broad Effect catch handler that `node` runs in directly, if any. */
export const enclosingBroadEffectHandler = (
  node: ESTree.Node,
  names: EffectModuleNames,
): Handler | undefined => {
  let current: ESTree.Node | null | undefined = node.parent
  while (current !== null && current !== undefined) {
    if (
      current.type === 'ArrowFunctionExpression' ||
      current.type === 'FunctionExpression'
    ) {
      return isBroadEffectCatchCall(current.parent, names) &&
        current.parent.arguments.includes(current)
        ? current
        : undefined
    }
    current = current.parent
  }
  return undefined
}

export const isInsideBroadEffectHandler = (
  node: ESTree.Node,
  names: EffectModuleNames,
): boolean => enclosingBroadEffectHandler(node, names) !== undefined

/** Whether `member` reads `_tag` from the handler's error parameter or its `reason`. */
export const readsHandlerError = (
  member: ESTree.MemberExpression,
  handler: Handler,
): boolean => {
  const [parameter] = handler.params
  if (parameter?.type !== 'Identifier') {
    return false
  }
  let subject = unwrapChain(member.object)
  if (isReasonTagMember(member) && subject?.type === 'MemberExpression') {
    subject = unwrapChain(subject.object)
  }
  return subject?.type === 'Identifier' && subject.name === parameter.name
}

export const isReasonTagMember = (node: ESTree.MemberExpression): boolean =>
  node.object.type === 'MemberExpression' &&
  ((!node.object.computed &&
    node.object.property.type === 'Identifier' &&
    node.object.property.name === 'reason') ||
    (node.object.computed &&
      isStringLiteral(node.object.property) &&
      node.object.property.value === 'reason'))

export const propertyName = (
  property: ESTree.ObjectProperty | ESTree.ObjectMethodProperty,
): string | undefined => {
  if (!property.computed && property.key.type === 'Identifier') {
    return property.key.name
  }
  if (
    property.key.type === 'Literal' &&
    typeof property.key.value === 'string'
  ) {
    return property.key.value
  }
  return undefined
}

/** Whether `member` discriminates the error of the broad Effect catch handler that `node` runs in. */
export const isHandlerErrorTag = (
  member: ESTree.MemberExpression,
  node: ESTree.Node,
  names: EffectModuleNames,
): boolean => {
  const handler = enclosingBroadEffectHandler(node, names)
  return handler !== undefined && readsHandlerError(member, handler)
}
