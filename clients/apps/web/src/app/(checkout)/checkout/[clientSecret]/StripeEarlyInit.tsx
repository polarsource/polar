import { STRIPE_JS_URL, STRIPE_OPTIONS } from '@/utils/stripe'

// Creates the Stripe instance as soon as stripe.js arrives, before hydration,
// so Stripe's iframes start loading while our JS is still downloading.
// loadCheckoutStripe picks it up.
export const StripeEarlyInit = ({
  publishableKey,
}: {
  publishableKey: string
}) => (
  <script
    // oxlint-disable-next-line react/no-danger
    dangerouslySetInnerHTML={{
      __html: `(function () {
  var key = ${JSON.stringify(publishableKey)};
  window.__polarStripe = {
    key: key,
    promise: new Promise(function (resolve) {
      var script = document.createElement('script');
      script.src = ${JSON.stringify(STRIPE_JS_URL)};
      script.async = true;
      // A failed tag left in the head makes @stripe/stripe-js wait on it forever.
      var fail = function () {
        script.remove();
        resolve(null);
      };
      script.onload = function () {
        if (!window.Stripe) return fail();
        resolve(window.Stripe(key, ${JSON.stringify(STRIPE_OPTIONS)}));
      };
      script.onerror = fail;
      document.head.appendChild(script);
    }),
  };
})();`,
    }}
  />
)
