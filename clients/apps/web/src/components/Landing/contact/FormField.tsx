import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { ReactNode } from 'react'

interface FormFieldProps {
  label: string
  htmlFor: string
  children: ReactNode
}

export const FormField = ({ label, htmlFor, children }: FormFieldProps) => (
  <Box flexDirection="column" rowGap="s">
    <Text as="label" htmlFor={htmlFor}>
      {label}
    </Text>
    {children}
  </Box>
)
