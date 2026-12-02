import { describe, expect, it } from 'vitest'
import { buildAiSetupPrompt } from './aiSetupPrompt'

describe('buildAiSetupPrompt', () => {
  it('hands off to the setup-polar skill with the organization and environment', () => {
    const prompt = buildAiSetupPrompt(
      { id: 'org_123', slug: 'acme' },
      'production',
    )

    expect(prompt).toContain('agent-toolkit/main/skills/setup-polar/SKILL.md')
    expect(prompt).toContain('Organization: `acme` (id: org_123)')
    expect(prompt).toContain('Environment: production')
  })
})
