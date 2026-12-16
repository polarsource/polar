import {
  fetchWithNetworkErrors,
  networkError,
  PolarClientError,
  PolarRateLimitError,
  PolarServerError,
  readText,
} from "../base";

export type IdentityTokenProvider = ((audience: string) => string | Promise<string>) & {
  readonly requiresApiAudience?: boolean;
};

export type WorkloadIdentityOptions = {
  provider: IdentityTokenProvider;
  audience?: string;
  scopes?: readonly string[];
} & (
  | { organizationId: string; platformId?: never; organizationExternalId?: never }
  | { platformId: string; organizationExternalId?: string; organizationId?: never }
);

export type WorkloadIdentity = (
  baseUrl: string,
  timeout?: number,
) => {
  resource: string;
  getAccessToken(signal?: AbortSignal): Promise<string>;
};

function waitForToken(token: Promise<string>, signal?: AbortSignal): Promise<string> {
  if (!signal) return token;
  return new Promise((resolve, reject) => {
    const onAbort = () => reject(networkError(signal.reason));
    signal.addEventListener("abort", onAbort, { once: true });
    if (signal.aborted) onAbort();
    token.then(resolve, reject).finally(() => signal.removeEventListener("abort", onAbort));
  });
}

export function workloadIdentity(options: WorkloadIdentityOptions): WorkloadIdentity {
  const { organizationId, platformId, organizationExternalId, provider, audience, scopes } =
    options;
  if (organizationExternalId === "" || (organizationExternalId !== undefined && !platformId)) {
    throw new TypeError("A non-empty organizationExternalId requires platformId");
  }
  if (
    (organizationId === undefined) === (platformId === undefined) ||
    organizationId === "" ||
    platformId === ""
  ) {
    throw new TypeError("Provide exactly one of organizationId or platformId");
  }

  return (baseUrl, timeout) => {
    const base = baseUrl.replace(/\/+$/, "");
    if (provider.requiresApiAudience && audience !== undefined && audience !== base) {
      throw new TypeError("The Polar CLI audience must match the Polar API base URL");
    }
    let resource = platformId
      ? `${base}/v1/platforms/${platformId}`
      : `${base}/v1/organizations/${organizationId}`;
    if (organizationExternalId) resource += `/organizations/external/${organizationExternalId}`;

    let token: string;
    let refreshAt = 0;
    let pending: Promise<string> | undefined;

    async function exchange(): Promise<string> {
      const signal =
        timeout === undefined ? undefined : AbortSignal.timeout(Math.ceil(timeout * 1000));
      const body = new URLSearchParams({
        grant_type: "urn:ietf:params:oauth:grant-type:token-exchange",
        subject_token_type: "urn:ietf:params:oauth:token-type:id_token",
        subject_token: await waitForToken(Promise.resolve(provider(audience ?? base)), signal),
        resource,
      });
      if (scopes?.length) body.set("scope", scopes.join(" "));
      const response = await fetchWithNetworkErrors(`${base}/v1/oauth2/token`, {
        method: "POST",
        body,
        redirect: "error",
        signal,
      });
      if (response.status === 429) {
        const retryAfter = response.headers.get("Retry-After");
        throw new PolarRateLimitError(429, retryAfter ? parseInt(retryAfter, 10) : null);
      }
      if (response.status >= 500)
        throw new PolarServerError(response.status, "Workload identity exchange failed");
      if (!response.ok)
        throw new PolarClientError(response.status, "Workload identity exchange failed");
      const data = JSON.parse(await readText(response));
      token = data.access_token;
      refreshAt = Date.now() + (data.expires_in - 60) * 1000;
      return token;
    }

    return {
      resource,
      async getAccessToken(signal) {
        if (signal?.aborted) throw networkError(signal.reason);
        if (Date.now() < refreshAt) return token;
        pending ??= exchange().finally(() => {
          pending = undefined;
        });
        return waitForToken(pending, signal);
      },
    };
  };
}
