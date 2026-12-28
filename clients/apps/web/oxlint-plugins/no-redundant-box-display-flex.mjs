const BOX_SOURCE = '@polar-sh/orbit/Box'

// Mirrors NON_FLEX_DEFAULT_ELEMENTS in packages/orbit/src/components/Box.tsx.
const NON_FLEX_DEFAULT_ELEMENTS = new Set(['span', 'label', 'li'])

const getStringLiteral = (value) => {
  if (!value) return undefined
  if (value.type === 'Literal' && typeof value.value === 'string') {
    return value.value
  }
  if (
    value.type === 'JSXExpressionContainer' &&
    value.expression.type === 'Literal' &&
    typeof value.expression.value === 'string'
  ) {
    return value.expression.value
  }
  return undefined
}

const findAttribute = (node, name) =>
  node.attributes.find(
    (attr) =>
      attr.type === 'JSXAttribute' &&
      attr.name.type === 'JSXIdentifier' &&
      attr.name.name === name,
  )

const noRedundantBoxDisplayFlex = {
  meta: {
    type: 'suggestion',
    fixable: 'code',
    docs: {
      description:
        'Disallow `display="flex"` on <Box /> elements that already default to flex',
    },
    schema: [],
    messages: {
      redundant:
        '<Box /> already defaults to display="flex" for this element. Remove the redundant prop.',
    },
  },
  create(context) {
    const isOrbitBox = (node) => {
      const name = node.name.name
      for (
        let scope = context.sourceCode.getScope(node);
        scope;
        scope = scope.upper
      ) {
        const variable = scope.set.get(name)
        if (!variable) continue
        const definition = variable.defs[0]
        return (
          definition?.type === 'ImportBinding' &&
          definition.node.type === 'ImportSpecifier' &&
          definition.node.imported.name === 'Box' &&
          definition.parent.source.value === BOX_SOURCE
        )
      }
      return false
    }

    return {
      JSXOpeningElement(node) {
        if (node.name.type !== 'JSXIdentifier' || !isOrbitBox(node)) return

        const display = findAttribute(node, 'display')
        if (!display || getStringLiteral(display.value) !== 'flex') return

        const as = findAttribute(node, 'as')
        if (as) {
          const element = getStringLiteral(as.value)
          if (element === undefined || NON_FLEX_DEFAULT_ELEMENTS.has(element)) {
            return
          }
        }
        if (
          node.attributes.some((attr) => attr.type === 'JSXSpreadAttribute')
        ) {
          return
        }

        context.report({
          node: display,
          messageId: 'redundant',
          fix(fixer) {
            const text = context.sourceCode.text
            let start = display.range[0]
            while (start > 0 && /\s/.test(text[start - 1])) start--
            return fixer.removeRange([start, display.range[1]])
          },
        })
      },
    }
  },
}

export default noRedundantBoxDisplayFlex
