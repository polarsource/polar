import {
  redactClaimTokens,
  redactEmailParams,
  redactSecretTokens,
} from '@/utils/telemetry'
import type { PostHogConfig } from 'posthog-js'

const redact = <T>(value: T): T =>
  redactSecretTokens(redactEmailParams(redactClaimTokens(value)))

export const posthogPrivacyConfig = {
  before_send: (event) => redact(event),
  // posthog-js sends the first-visit URL to /flags without calling before_send,
  // so the stored copy has to be redacted too.
  loaded: (posthog) => {
    posthog.register({
      $initial_person_info: redact(
        posthog.get_property('$initial_person_info') ?? {
          r: document.referrer || '$direct',
          u: window.location.href,
        },
      ),
    })
  },
  // Full DOM snapshots are compressed before before_send sees them.
  session_recording: {
    maskAttributeFn: (_name, value) => redact(value),
  },
} satisfies Partial<PostHogConfig>
