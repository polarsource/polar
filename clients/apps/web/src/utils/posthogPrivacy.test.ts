import posthog, { type CaptureResult } from 'posthog-js'
import { describe, expect, it } from 'vitest'
import { posthogPrivacyConfig } from './posthogPrivacy'

describe('posthogPrivacyConfig', () => {
  it('keeps the email in the URL out of what PostHog sends', () => {
    window.history.replaceState(
      {},
      '',
      '/org/portal/request?email=jane%40example.com',
    )
    const events: (CaptureResult | null)[] = []

    const client = posthog.init(
      'phc_test',
      {
        ...posthogPrivacyConfig,
        advanced_disable_flags: true,
        capture_pageview: false,
        persistence: 'memory',
        person_profiles: 'always',
        before_send: [
          posthogPrivacyConfig.before_send,
          (event) => {
            events.push(event)
            return null
          },
        ],
      },
      'privacy-test',
    )
    client.capture('$pageview')

    const sent = JSON.stringify(events)
    expect(sent).toContain('email={email}')
    expect(sent).not.toContain('jane')
    // What /flags is sent as the first-visit person properties.
    const initial = JSON.stringify(client.persistence?.get_initial_props())
    expect(initial).toContain('email={email}')
    expect(initial).not.toContain('jane')
  })

  it('masks the email in link attributes recorded by session replay', () => {
    expect(
      posthogPrivacyConfig.session_recording.maskAttributeFn(
        'href',
        '/org/portal/request?email=jane%40example.com',
      ),
    ).toBe('/org/portal/request?email={email}')
  })
})
