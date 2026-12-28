import { GoogleAuth } from "google-auth-library";

import type { IdentityTokenProvider } from "./index";

export function gcp(auth = new GoogleAuth()): IdentityTokenProvider {
  return async (audience) => {
    const client = await auth.getIdTokenClient(audience);
    return client.idTokenProvider.fetchIdToken(audience);
  };
}
