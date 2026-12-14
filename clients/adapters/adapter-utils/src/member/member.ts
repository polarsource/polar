type ResolveMember<TRequest> = (
  request: TRequest,
) => Promise<string | undefined>

/** Member opening the portal. A team customer's session needs one. */
export type MemberOption<TRequest> =
  | { getMemberId?: ResolveMember<TRequest>; getExternalMemberId?: never }
  | { getMemberId?: never; getExternalMemberId?: ResolveMember<TRequest> }
