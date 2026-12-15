import { PolarError } from "../base";

export type IdentityTokenProvider = (audience: string) => string | Promise<string>;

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
  getAccessToken(): Promise<string>;
};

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
    let resource = platformId
      ? `${base}/v1/platforms/${platformId}`
      : `${base}/v1/organizations/${organizationId}`;
    if (organizationExternalId) resource += `/organizations/external/${organizationExternalId}`;

    let token: string;
    let refreshAt = 0;
    let pending: Promise<string> | undefined;

    async function exchange(): Promise<string> {
      const body = new URLSearchParams({
        grant_type: "urn:ietf:params:oauth:grant-type:token-exchange",
        subject_token_type: "urn:ietf:params:oauth:token-type:id_token",
        subject_token: await provider(audience ?? base),
        resource,
      });
      if (scopes?.length) body.set("scope", scopes.join(" "));
      const response = await fetch(`${base}/v1/oauth2/token`, {
        method: "POST",
        body,
        redirect: "error",
        signal: timeout === undefined ? undefined : AbortSignal.timeout(Math.ceil(timeout * 1000)),
      });
      if (!response.ok)
        throw new PolarError(`Workload identity exchange failed (HTTP ${response.status})`);
      const data = await response.json();
      token = data.access_token;
      refreshAt = Date.now() + (data.expires_in - 60) * 1000;
      return token;
    }

    return {
      resource,
      getAccessToken() {
        if (Date.now() < refreshAt) return Promise.resolve(token);
        pending ??= exchange().finally(() => {
          pending = undefined;
        });
        return pending;
      },
    };
  };
}
