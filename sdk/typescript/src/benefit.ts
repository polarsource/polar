/** A benefit the customer holds. */
export interface GrantedBenefit {
  /** Polar benefit ID: the version granted. */
  id: string;
  /** Application benefit ID, shared by every version of the benefit. */
  external_id: string | null;
  /** The benefit's metadata. */
  metadata: Record<string, string | number | boolean>;
}
