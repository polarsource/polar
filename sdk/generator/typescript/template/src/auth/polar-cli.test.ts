import { createHmac } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { createPolar } from "../{{ (ir.versions[-2] | default(ir.versions[0])).version }}/client";
import { workloadIdentity } from "./index";
import { polarCLI } from "./polar-cli";

const sandbox = "https://sandbox-api.polar.sh";
const production = "https://api.polar.sh";
let directory: string;
let calls: string;

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "polar-cli-"));
  calls = join(directory, "calls");
  vi.stubEnv("PATH", directory);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.useRealTimers();
  rmSync(directory, { recursive: true, force: true });
});

function installCLI(script: string) {
  writeFileSync(
    join(directory, "polar"),
    `#!/bin/sh
echo "$*" >> "${calls}"
${script}
`,
    { mode: 0o700 },
  );
}

function signedToken(origin: string, jti: string) {
  const encode = (data: object) => Buffer.from(JSON.stringify(data)).toString("base64url");
  const claims = {
    iss: origin,
    aud: origin,
    sub: "019354d6-571b-7cae-9f88-308b27fa548e",
    type: "user_identity_assertion",
    jti,
  };
  const payload = `${encode({ alg: "HS256" })}.${encode(claims)}`;
  const signature = createHmac("sha256", "test").update(payload).digest("base64url");
  return `${payload}.${signature}`;
}

it.each([
  ["sandbox", sandbox, { platformId: "p" }, "platforms/p"],
  ["production", production, { organizationId: "o" }, "organizations/o"],
  [
    "sandbox",
    sandbox,
    { platformId: "p", organizationExternalId: "acme" },
    "platforms/p/organizations/external/acme",
  ],
] as const)(
  "uses the %s CLI login and renews only on exchange for %s/%o",
  async (environment, origin, target, resource) => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.stubEnv("POLAR_API_URL", "https://other.example");
    vi.stubEnv("POLAR_ACCESS_TOKEN", "unused");
    const first = signedToken(origin, "1");
    const second = signedToken(origin, "2");
    installCLI(`test -z "$POLAR_API_URL$POLAR_ACCESS_TOKEN" || exit 1
if test -f "${directory}/issued"; then echo ${second}; else echo ${first}; fi
: > "${directory}/issued"`);
    const exchanged: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
      if (url === `${origin}/v1/oauth2/token`) {
        const body = new URLSearchParams(String(init?.body));
        expect(body.get("resource")).toBe(`${origin}/v1/${resource}`);
        exchanged.push(body.get("subject_token")!);
        return Response.json({ access_token: "access", expires_in: 3600 });
      }
      expect(new Headers(init?.headers).get("authorization")).toBe("Bearer access");
      return Response.json({ items: [] });
    });
    const polar = createPolar({
      environment,
      accessToken: workloadIdentity({ ...target, provider: polarCLI() }),
    });
    await polar.products.list();
    await polar.products.list();
    expect(exchanged).toEqual([first]);
    vi.advanceTimersByTime(3540_000);
    await polar.products.list();
    await polar.close();
    expect(exchanged).toEqual([first, second]);
    expect(readFileSync(calls, "utf8")).toBe(`auth identity-token --${environment}\n`.repeat(2));
  },
);

it("gets a different assertion after a failed exchange", async () => {
  const first = signedToken(sandbox, "1");
  const second = signedToken(sandbox, "2");
  installCLI(`echo ${first}`);
  const fetch = vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(new Response(null, { status: 400 }))
    .mockResolvedValueOnce(Response.json({ access_token: "access", expires_in: 3600 }));
  const identity = workloadIdentity({ organizationId: "o", provider: polarCLI() })(sandbox);
  await expect(identity.getAccessToken()).rejects.toThrow("400");
  installCLI(`echo ${second}`);
  await expect(identity.getAccessToken()).resolves.toBe("access");
  expect(
    fetch.mock.calls.map(([, init]) =>
      new URLSearchParams(String(init?.body)).get("subject_token"),
    ),
  ).toEqual([first, second]);
});

it.each([
  [production, sandbox],
  ["https://other.example", production],
  ["https://other.example", undefined],
])("rejects base %s and audience %s before starting the CLI", async (base, audience) => {
  installCLI("exit 1");
  const identity = workloadIdentity({ organizationId: "o", provider: polarCLI(), audience });
  await expect(async () => identity(base!).getAccessToken()).rejects.toThrow("Polar CLI");
  expect(existsSync(calls)).toBe(false);
});

it("uses the local CLI login for a local Polar API", async () => {
  const token = signedToken("http://127.0.0.1:8000", "1");
  installCLI(`echo ${token}`);
  await expect(polarCLI()("http://127.0.0.1:8000")).resolves.toBe(token);
  expect(readFileSync(calls, "utf8")).toBe("auth identity-token --local\n");
});

it("explains how to install the CLI when missing", async () => {
  await expect(polarCLI()(sandbox)).rejects.toThrow("Install the Polar CLI");
});

it.each([
  ["echo secret; echo secret >&2; exit 1", "polar auth login --sandbox --new-session"],
  ["echo", "Update the Polar CLI"],
  ["echo secret; echo help", "Update the Polar CLI"],
  ["exec /bin/sleep 10", "timed out"],
])(
  "reports %s without exposing output or trying another environment",
  async (script, message) => {
    installCLI(script);
    const result = polarCLI()(sandbox);
    await expect(result).rejects.toThrow(message);
    await expect(result).rejects.not.toThrow("secret");
    expect(readFileSync(calls, "utf8")).toBe("auth identity-token --sandbox\n");
  },
  10_000,
);
