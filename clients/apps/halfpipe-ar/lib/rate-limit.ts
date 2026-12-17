import { PolarRateLimitError } from '@polar-sh/sdk'

// All organizations share the platform's request budget.
let resumeAt = 0

export async function polarRequest<T>(send: () => Promise<T>): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    while (resumeAt > Date.now()) {
      await new Promise((resolve) => setTimeout(resolve, resumeAt - Date.now()))
    }
    try {
      return await send()
    } catch (error) {
      if (!(error instanceof PolarRateLimitError)) throw error
      const seconds =
        error.retryAfter && error.retryAfter > 0
          ? error.retryAfter
          : 2 ** attempt
      resumeAt = Math.max(resumeAt, Date.now() + seconds * 1000)
      if (attempt >= 2) throw error
    }
  }
}
