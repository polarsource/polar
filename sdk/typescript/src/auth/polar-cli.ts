import { execFile } from "node:child_process";

import type { IdentityTokenProvider } from "./index";

import { PolarError } from "../base";

export function polarCLI(): IdentityTokenProvider {
  return Object.assign(getIdentityToken, { requiresApiAudience: true });
}

async function getIdentityToken(audience: string): Promise<string> {
  let flag: string;
  switch (audience) {
    case "https://api.polar.sh":
      flag = "--production";
      break;
    case "https://sandbox-api.polar.sh":
      flag = "--sandbox";
      break;
    case "http://127.0.0.1:8000":
      flag = "--local";
      break;
    default:
      throw new TypeError("The Polar CLI requires the production, sandbox or local API");
  }

  const env = { ...process.env };
  delete env.POLAR_API_URL;
  delete env.POLAR_ACCESS_TOKEN;
  return new Promise((resolve, reject) => {
    const child = execFile(
      "polar",
      ["auth", "identity-token", flag],
      { env, timeout: 5000 },
      (error, stdout) => {
        if (error) {
          if (error.code === "ENOENT") {
            reject(new PolarError("Install the Polar CLI and ensure polar is on PATH."));
          } else if (error.killed) {
            reject(new PolarError("Polar CLI timed out. Check your keychain and retry."));
          } else {
            reject(
              new PolarError(
                `Update the Polar CLI and run polar auth login ${flag} --new-session.`,
              ),
            );
          }
          return;
        }
        const token = stdout.trim();
        if (!/^[\w-]+\.[\w-]+\.[\w-]+$/.test(token)) {
          reject(new PolarError("Polar CLI returned no valid ID token. Update the Polar CLI."));
          return;
        }
        resolve(token);
      },
    );
    child.stdin?.end();
  });
}
