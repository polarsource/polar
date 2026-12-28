import { redactClaimTokens, redactEmailParams } from '@/utils/telemetry'
import type { PostHogConfig } from 'posthog-js'

export const posthogPrivacyConfig = {
  before_send: (event) => redactEmailParams(redactClaimTokens(event)),
  // posthog-js sends the first-visit URL to /flags without calling before_send,
  // so the stored copy has to be redacted too.
  loaded: (posthog) => {
    posthog.register({
      $initial_person_info: redactEmailParams(
        posthog.get_property('$initial_person_info') ?? {
          r: document.referrer || '$direct',
          u: window.location.href,
        },
      ),
    })
  },
  // Full DOM snapshots are compressed before before_send sees them.
  session_recording: {
    maskAttributeFn: (_name, value) => redactEmailParams(value),
  },
} satisfies Partial<PostHogConfig>
