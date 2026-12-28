import { getVercelOidcToken } from "@vercel/oidc";

import type { IdentityTokenProvider } from "./index";

export function vercel(): IdentityTokenProvider {
  return (audience) => getVercelOidcToken({ audience, jti: crypto.randomUUID(), skipCache: true });
}
