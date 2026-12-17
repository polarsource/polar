import { GetWebIdentityTokenCommand, STSClient } from "@aws-sdk/client-sts";

import type { IdentityTokenProvider } from "./index";

export function aws(client = new STSClient({})): IdentityTokenProvider {
  return async (audience) => {
    const { WebIdentityToken } = await client.send(
      new GetWebIdentityTokenCommand({ Audience: [audience], SigningAlgorithm: "RS256" }),
    );
    if (!WebIdentityToken) throw new Error("AWS STS returned no identity token");
    return WebIdentityToken;
  };
}
