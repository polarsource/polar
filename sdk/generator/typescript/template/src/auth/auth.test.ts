import { STSClient } from "@aws-sdk/client-sts";
import { getVercelOidcToken } from "@vercel/oidc";
import { GoogleAuth, IdTokenClient } from "google-auth-library";
import { afterEach, expect, it, vi } from "vitest";

import { createPolar } from "../{{ (ir.versions[-2] | default(ir.versions[0])).version }}/client";
import { PolarNetworkError, PolarRateLimitError, PolarServerError } from "../base";
import { aws } from "./aws";
import { gcp } from "./gcp";
import { githubActions } from "./github-actions";
import { workloadIdentity } from "./index";
import { vercel } from "./vercel";

vi.mock("@vercel/oidc", () => ({ getVercelOidcToken: vi.fn() }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.useRealTimers();
});

const sandbox = "https://sandbox-api.polar.sh";

it("preserves retryable exchange errors", async () => {
  const identity = workloadIdentity({ organizationId: "org", provider: () => "id" })(sandbox);
  vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(new Response(null, { status: 429, headers: { "Retry-After": "12" } }))
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockRejectedValueOnce(new TypeError("fetch failed"));
  const limited = identity.getAccessToken();
  await expect(limited).rejects.toBeInstanceOf(PolarRateLimitError);
  await expect(limited).rejects.toMatchObject({ retryAfter: 12 });
  await expect(identity.getAccessToken()).rejects.toBeInstanceOf(PolarServerError);
  await expect(identity.getAccessToken()).rejects.toBeInstanceOf(PolarNetworkError);
});

it("lets callers abort or time out independently while sharing a provider", async () => {
  let release!: (token: string) => void;
  const provider = vi.fn(
    () =>
      new Promise<string>((resolve) => {
        release = resolve;
      }),
  );
  const accessToken = workloadIdentity({ platformId: "platform", provider });
  const polar = createPolar({ accessToken, organizationId: "org" });
  const acme = createPolar({ accessToken, organizationExternalId: "acme" });
  const fetch = vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(Response.json({ access_token: "polar", expires_in: 3600 }))
    .mockResolvedValueOnce(Response.json({ items: [] }));
  await expect(polar.products.list({}, { signal: AbortSignal.abort() })).rejects.toBeInstanceOf(
    PolarNetworkError,
  );
  expect(provider).not.toHaveBeenCalled();
  const controller = new AbortController();
  const cancelled = polar.products.list({}, { signal: controller.signal });
  const other = acme.products.list();
  controller.abort();
  await expect(cancelled).rejects.toBeInstanceOf(PolarNetworkError);
  await expect(polar.products.list({}, { timeout: 0.01 })).rejects.toBeInstanceOf(
    PolarNetworkError,
  );
  expect(fetch).not.toHaveBeenCalled();
  release("id");
  await other;
  expect(provider).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledTimes(2);
  await polar.close();
  await acme.close();
});

it("isolates pending exchanges by client timeout but shares the cached token", async () => {
  const provider = vi.fn().mockReturnValueOnce(new Promise(() => {})).mockResolvedValue("id");
  const identity = workloadIdentity({ platformId: "platform", provider });
  const short = identity(sandbox, 0.01);
  const long = identity(sandbox, 5);
  vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
    Response.json({ access_token: "polar", expires_in: 3600 }),
  );

  await Promise.all([
    expect(short.getAccessToken()).rejects.toBeInstanceOf(PolarNetworkError),
    expect(long.getAccessToken()).resolves.toBe("polar"),
  ]);
  await expect(short.getAccessToken()).resolves.toBe("polar");
  expect(provider).toHaveBeenCalledTimes(2);
});

it("retries after a stalled provider reaches the client timeout", async () => {
  const provider = vi
    .fn()
    .mockReturnValueOnce(new Promise(() => {}))
    .mockResolvedValueOnce("id");
  const identity = workloadIdentity({ organizationId: "org", provider })(sandbox, 0.01);
  vi.spyOn(globalThis, "fetch").mockResolvedValue(
    Response.json({ access_token: "polar", expires_in: 3600 }),
  );
  await expect(identity.getAccessToken()).rejects.toBeInstanceOf(PolarNetworkError);
  await expect(identity.getAccessToken()).resolves.toBe("polar");
});

it("shares an exchange across concurrent requests and refreshes one minute early", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  const provider = vi.fn().mockResolvedValueOnce("id-1").mockResolvedValueOnce("id-2");
  const accessToken = workloadIdentity({
    provider,
    platformId: "platform",
    scopes: ["products:read"],
  });
  const polar = createPolar({ environment: "sandbox", accessToken, organizationId: "org" });
  const acme = createPolar({ baseUrl: sandbox + "/", accessToken, organizationExternalId: "acme" });
  const tokens: string[] = [];
  const organizations: string[] = [];
  const exchanges: URLSearchParams[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    const headers = new Headers(init?.headers);
    if (url === `${sandbox}/v1/oauth2/token`) {
      expect(headers.has("authorization")).toBe(false);
      expect(headers.has("polar-organization")).toBe(false);
      exchanges.push(new URLSearchParams(String(init?.body)));
      return Response.json({ access_token: `polar-${exchanges.length}`, expires_in: 3600 });
    }
    tokens.push(headers.get("authorization")!);
    organizations.push(headers.get("polar-organization")!);
    return Response.json({ items: [] });
  });
  await polar.products.list({}, { accessToken: "override" });
  expect(provider).not.toHaveBeenCalled();
  await Promise.all([polar.products.list(), acme.products.list()]);
  expect(organizations.slice(1).sort()).toEqual(["external/acme", "org"]);
  vi.advanceTimersByTime(3_539_000);
  await acme.products.list();
  expect(provider).toHaveBeenCalledTimes(1);
  vi.advanceTimersByTime(1000);
  await Promise.all([acme.products.list(), polar.products.list()]);
  expect(provider).toHaveBeenCalledWith(sandbox);
  expect(exchanges).toHaveLength(2);
  expect(Object.fromEntries(exchanges[0])).toEqual({
    grant_type: "urn:ietf:params:oauth:grant-type:token-exchange",
    subject_token_type: "urn:ietf:params:oauth:token-type:id_token",
    resource: `${sandbox}/v1/platforms/platform`,
    subject_token: "id-1",
    scope: "products:read",
  });
  expect(exchanges[1].get("subject_token")).toBe("id-2");
  expect(tokens).toEqual([
    "Bearer override",
    "Bearer polar-1",
    "Bearer polar-1",
    "Bearer polar-1",
    "Bearer polar-2",
    "Bearer polar-2",
  ]);
  await polar.close();
  await acme.close();
});

it("retries after a failed exchange and isolates identities, resources and API bases", async () => {
  const provider = vi.fn(() => "id");
  const options = { platformId: "platform", provider, audience: "custom" };
  const identity = workloadIdentity(options);
  const first = identity(sandbox);
  const second = identity("https://api.polar.sh");
  const grant = workloadIdentity({ ...options, organizationExternalId: "acme" })(sandbox);
  expect(grant.resource).toBe(`${sandbox}/v1/platforms/platform/organizations/external/acme`);
  vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(new Response(null, { status: 400 }))
    .mockResolvedValueOnce(Response.json({ access_token: "sandbox", expires_in: 3600 }))
    .mockResolvedValueOnce(Response.json({ access_token: "production", expires_in: 3600 }))
    .mockResolvedValueOnce(Response.json({ access_token: "separate", expires_in: 3600 }))
    .mockResolvedValueOnce(Response.json({ access_token: "acme", expires_in: 3600 }));
  await expect(first.getAccessToken()).rejects.toThrow("400");
  expect(await identity(sandbox).getAccessToken()).toBe("sandbox");
  expect(await second.getAccessToken()).toBe("production");
  expect(await workloadIdentity(options)(sandbox).getAccessToken()).toBe("separate");
  expect(await grant.getAccessToken()).toBe("acme");
  expect(await first.getAccessToken()).toBe("sandbox");
  expect(provider).toHaveBeenCalledWith("custom");
});

it("requires a platform for external IDs", () => {
  const provider = () => "id";
  // @ts-expect-error External IDs are platform-scoped.
  expect(() => workloadIdentity({ provider, organizationExternalId: "acme" })).toThrow(
    "platformId",
  );
  expect(workloadIdentity({ provider, platformId: "platform" })(sandbox).resource).toBe(
    `${sandbox}/v1/platforms/platform`,
  );
});

it("requests a signed AWS identity token", async () => {
  const send = vi.fn().mockResolvedValue({ WebIdentityToken: "aws-token" });
  const client = Object.assign(new STSClient({}), { send });
  expect(await aws(client)(sandbox)).toBe("aws-token");
  expect(send).toHaveBeenCalledWith(
    expect.objectContaining({ input: { Audience: [sandbox], SigningAlgorithm: "RS256" } }),
  );
});

it("preserves the GitHub Actions runner URL parameters", async () => {
  vi.stubEnv("ACTIONS_ID_TOKEN_REQUEST_URL", "https://actions.test/token?api-version=2");
  vi.stubEnv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "job-token");
  const fetch = vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(Response.json({ value: "github-token" }));
  expect(await githubActions()(sandbox)).toBe("github-token");
  const [url, init] = fetch.mock.calls[0];
  expect(Object.fromEntries(new URL(String(url)).searchParams)).toEqual({
    "api-version": "2",
    audience: sandbox,
  });
  expect(new Headers(init?.headers).get("authorization")).toBe("Bearer job-token");
});

it("requests a Google ID token for the audience", async () => {
  const auth = new GoogleAuth();
  const fetchIdToken = vi.fn(async () => "google-token");
  vi.spyOn(auth, "getIdTokenClient").mockResolvedValue(
    new IdTokenClient({ targetAudience: sandbox, idTokenProvider: { fetchIdToken } }),
  );
  expect(await gcp(auth)(sandbox)).toBe("google-token");
  expect(fetchIdToken).toHaveBeenCalledWith(sandbox);
});

it("requests a fresh Vercel JWT ID on each exchange", async () => {
  const getToken = vi.mocked(getVercelOidcToken).mockResolvedValue("vercel-token");
  const provider = vercel();
  expect(await provider(sandbox)).toBe("vercel-token");
  await provider(sandbox);
  expect(getToken).toHaveBeenCalledWith({
    audience: sandbox,
    jti: expect.any(String),
    skipCache: true,
  });
  expect(getToken.mock.calls[0][0]?.jti).not.toBe(getToken.mock.calls[1][0]?.jti);
});
