import { RuleTester } from 'oxlint/plugins-dev'
import rule from './no-redundant-box-display-flex.mjs'

const ruleTester = new RuleTester({
  languageOptions: {
    sourceType: 'module',
    parserOptions: { ecmaFeatures: { jsx: true } },
  },
})

const IMPORT = `import { Box } from '@polar-sh/orbit/Box'\n`

ruleTester.run('no-redundant-box-display-flex', rule, {
  valid: [
    { code: `${IMPORT}const A = () => <Box flexDirection="column" />` },
    { code: `${IMPORT}const A = () => <Box display="grid" />` },
    { code: `${IMPORT}const A = () => <Box display="none" />` },
    { code: `${IMPORT}const A = () => <Box as="span" display="flex" />` },
    { code: `${IMPORT}const A = () => <Box as="label" display="flex" />` },
    { code: `${IMPORT}const A = () => <Box as="li" display={'flex'} />` },
    { code: `${IMPORT}const A = ({ el }) => <Box as={el} display="flex" />` },
    {
      code: `${IMPORT}const A = () => <Box display={{ base: 'flex', md: 'none' }} />`,
    },
    { code: `${IMPORT}const A = ({ d }) => <Box display={d} />` },
    {
      code: `${IMPORT}const A = (props) => <Box {...props} display="flex" />`,
    },
    {
      code: `import { Grid } from '@polar-sh/orbit/Grid'\nconst A = () => <Grid display="flex" />`,
    },
    {
      code: `import { GridItem } from '@polar-sh/orbit/GridItem'\nconst A = () => <GridItem display="flex" />`,
    },
    {
      code: `import { Box } from '@/components/Metrics/Box'\nconst A = () => <Box display="flex" />`,
    },
    { code: `const Box = () => null\nconst A = () => <Box display="flex" />` },
    {
      code: `${IMPORT}const A = ({ Box }) => <Box display="flex" />`,
    },
    {
      code: `${IMPORT}const A = () => {\n  const Box = () => null\n  return <Box display="flex" />\n}`,
    },
  ],
  invalid: [
    {
      code: `${IMPORT}const A = ({ Box: Inner }) => <Box display="flex" />`,
      output: `${IMPORT}const A = ({ Box: Inner }) => <Box />`,
      errors: [{ messageId: 'redundant' }],
    },
    {
      code: `${IMPORT}const A = () => <Box display="flex" gap="m" />`,
      output: `${IMPORT}const A = () => <Box gap="m" />`,
      errors: [{ messageId: 'redundant' }],
    },
    {
      code: `${IMPORT}const A = () => <Box gap="m" display={'flex'} />`,
      output: `${IMPORT}const A = () => <Box gap="m" />`,
      errors: [{ messageId: 'redundant' }],
    },
    {
      code: `${IMPORT}const A = () => <Box display={"flex"}>x</Box>`,
      output: `${IMPORT}const A = () => <Box>x</Box>`,
      errors: [{ messageId: 'redundant' }],
    },
    {
      code: `${IMPORT}const A = () => <Box as="section" display="flex" />`,
      output: `${IMPORT}const A = () => <Box as="section" />`,
      errors: [{ messageId: 'redundant' }],
    },
    {
      code: `${IMPORT}const A = () => <Box as={'ul'} display="flex" />`,
      output: `${IMPORT}const A = () => <Box as={'ul'} />`,
      errors: [{ messageId: 'redundant' }],
    },
    {
      code: `import { Box as OrbitBox } from '@polar-sh/orbit/Box'\nconst A = () => <OrbitBox display="flex" />`,
      output: `import { Box as OrbitBox } from '@polar-sh/orbit/Box'\nconst A = () => <OrbitBox />`,
      errors: [{ messageId: 'redundant' }],
    },
    {
      code: `${IMPORT}const A = () => (\n  <Box\n    display="flex"\n    gap="m"\n  >\n    x\n  </Box>\n)`,
      output: `${IMPORT}const A = () => (\n  <Box\n    gap="m"\n  >\n    x\n  </Box>\n)`,
      errors: [{ messageId: 'redundant' }],
    },
  ],
})

console.log('no-redundant-box-display-flex: all tests passed')
