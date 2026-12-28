import { describe, expect, test } from 'vitest'
import type { SetupStep } from '@/schemas/AgentSetup'
import { setupUsage } from '@/utils/agent-setup'

const result = (steps: ReadonlyArray<SetupStep>) => ({
  clients: [],
  skills: [],
  steps,
})

describe('setupUsage', () => {
  test('reports nothing when every step worked', () => {
    expect(
      setupUsage(
        result([
          { target: 'claude-code', name: 'Claude Code', outcome: 'installed' },
          { target: 'codex', name: 'Codex', outcome: 'unchanged' },
        ]),
      ),
    ).toEqual({})
  })

  test('names each failed step and why it failed', () => {
    expect(
      setupUsage(
        result([
          { target: 'claude-code', name: 'Claude Code', outcome: 'installed' },
          {
            target: 'codex',
            name: 'Codex',
            outcome: 'failed',
            detail: 'Codex did not respond within 15s.',
          },
          {
            target: 'skills',
            name: 'Polar skills (project)',
            outcome: 'failed',
          },
        ]),
      ),
    ).toEqual({
      setup_failed: ['codex', 'skills'],
      setup_failure_reasons: [
        'codex: Codex did not respond within 15s.',
        'skills: unknown',
      ],
    })
  })
})
