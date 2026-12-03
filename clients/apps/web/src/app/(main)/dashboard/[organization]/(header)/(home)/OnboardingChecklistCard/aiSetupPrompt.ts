import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'

const SKILL_URL =
  'https://raw.githubusercontent.com/polarsource/agent-toolkit/main/skills/setup-polar/SKILL.md'

export const buildAiSetupPrompt = (
  organization: schemas['Organization'],
): string => `# Set up Polar in this project

Follow Polar's \`setup-polar\` skill from the top. If it is not loaded in this session, read it here first:
${SKILL_URL}

The other Polar skills it hands off to are at the same address, with their name in place of \`setup-polar\`. Follow the skills over what you remember about Polar.

Use my existing organization:

- Organization: \`${organization.slug}\` (id: ${organization.id})
- Environment: ${CONFIG.IS_SANDBOX ? 'sandbox' : 'production'}
`
