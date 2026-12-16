import type { IdentityTokenProvider } from "./index";

import { fetchWithNetworkErrors, readText } from "../base";

export function githubActions(): IdentityTokenProvider {
  return async (audience) => {
    const { ACTIONS_ID_TOKEN_REQUEST_URL: url, ACTIONS_ID_TOKEN_REQUEST_TOKEN: token } =
      process.env;
    if (!url || !token) throw new Error("GitHub Actions requires the id-token: write permission");
    const endpoint = new URL(url);
    endpoint.searchParams.set("audience", audience);
    const response = await fetchWithNetworkErrors(endpoint, {
      headers: { Authorization: `Bearer ${token}` },
      redirect: "error",
    });
    if (!response.ok)
      throw new Error(`GitHub Actions token request failed (HTTP ${response.status})`);
    return JSON.parse(await readText(response)).value;
  };
}
