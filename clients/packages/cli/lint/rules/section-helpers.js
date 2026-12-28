import { isFile, isMember, isTest } from '../ast.js'

const PRIMITIVES = ['heading', 'box', 'boxTop', 'boxRows', 'boxBottom']
const NUMBER = /\b\d{2} \//

export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Headings and boxes are drawn by utils/sections, so every command looks the same.',
    },
    messages: {
      primitive:
        'Use section, sectionOpen, sectionRows, sectionClose or heading from utils/sections instead of ui.{{name}}.',
      numbered:
        'Sections number themselves. Pass the title alone to section or progress.open.',
    },
  },
  create(context) {
    if (
      isTest(context) ||
      isFile(context, 'utils/ui.ts', 'utils/sections.ts', 'utils/progress.ts')
    ) {
      return {}
    }
    const numbered = (node, text) => {
      if (NUMBER.test(text)) context.report({ node, messageId: 'numbered' })
    }
    return {
      MemberExpression(node) {
        const name = PRIMITIVES.find((primitive) =>
          isMember(node, 'ui', primitive),
        )
        if (name)
          context.report({ node, messageId: 'primitive', data: { name } })
      },
      Literal(node) {
        if (typeof node.value === 'string') numbered(node, node.value)
      },
      TemplateElement(node) {
        numbered(node, node.value.cooked ?? node.value.raw)
      },
    }
  },
}
