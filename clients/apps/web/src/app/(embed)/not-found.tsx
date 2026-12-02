import CheckoutFallback from "@/components/Checkout/CheckoutFallback";

export default function NotFound() {
  return (
    <CheckoutFallback
      title="Page not found"
      description="This link is invalid or has expired."
    />
  );
}
