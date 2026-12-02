"use client";

import CheckoutFallback from "@/components/Checkout/CheckoutFallback";
import { reloadOnStaleChunk } from "@/utils/staleChunk";
import * as Sentry from "@sentry/nextjs";
import { useEffect } from "react";

export default function Error({
  error,
}: {
  error: Error & { digest?: string };
}) {
  useEffect(() => {
    if (reloadOnStaleChunk(error)) return;
    Sentry.captureException(error);
  }, [error]);

  return (
    <CheckoutFallback
      title="Something went wrong"
      description="Please try again in a moment."
      digest={error.digest}
    />
  );
}
