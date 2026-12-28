# Webhook validation

Use these instructions whenever implementing or modifying a Polar webhook receiver.

## Receiver requirements

1. Run the webhook raw-body parser before any middleware that consumes or transforms the request body.
2. Read the unmodified request body as a string or `Uint8Array`.
3. Pass the raw body, request headers, and server-side signing secret to the versioned `webhooks.validateEvent`.
4. Reject invalid signatures before parsing or processing the payload.
5. Use the `webhook-id` header as a durable deduplication key.
6. Persist or enqueue the verified event and respond with a 2xx within two seconds.
7. Make the worker idempotent because failed deliveries can be retried.

## Express receiver

Use `express.raw` on the webhook route and register the route before `app.use(express.json())` or any other body parser. Once an earlier parser consumes the stream, `express.raw` cannot recover the signed bytes. If route ordering cannot guarantee this, retain the original `Buffer` through the earlier parser's `verify` option and validate that buffer; never reserialize `request.body`.

Replace `enqueueVerifiedWebhook` with a durable, idempotent application operation. Enforce uniqueness on `webhookId`; an in-memory set is not sufficient.

```typescript
import express from "express";
import { webhooks } from "@polar-sh/sdk/{{ (ir.versions[-2] | default({})).version }}";

const webhookSecret = process.env.POLAR_WEBHOOK_SECRET;
if (!webhookSecret) {
  throw new Error("POLAR_WEBHOOK_SECRET is required");
}

const app = express();

// Register this route before app.use(express.json()).
app.post(
  "/webhooks/polar",
  express.raw({ type: "application/json" }),
  async (request, response, next) => {
    const headers = {
      "webhook-id": request.header("webhook-id") ?? "",
      "webhook-timestamp": request.header("webhook-timestamp") ?? "",
      "webhook-signature": request.header("webhook-signature") ?? "",
    };

    try {
      const event = await webhooks.validateEvent(
        request.body,
        headers,
        webhookSecret,
      );
      await enqueueVerifiedWebhook({
        webhookId: headers["webhook-id"],
        event,
      });
      response.sendStatus(202);
    } catch (error) {
      if (error instanceof webhooks.PolarWebhookVerificationError) {
        response.status(403).json({ error: "Invalid webhook signature" });
        return;
      }
      if (error instanceof webhooks.PolarWebhookUnknownTypeError) {
        console.warn("Ignoring unsupported signed Polar webhook", {
          eventType: error.eventType,
        });
        response.sendStatus(202);
        return;
      }
      if (error instanceof webhooks.PolarWebhookError) {
        response.status(400).json({ error: "Invalid webhook payload" });
        return;
      }
      next(error);
    }
  },
);

app.use(express.json());
```

Acknowledging an unknown but correctly signed event avoids repeated delivery failures when the selected SDK version does not recognize a newer event type. If the application requires strict processing of every subscribed event, alert on the unknown type and upgrade deliberately.

Pass unexpected errors to `next` so Express 4 and Express 5 error middleware can produce a 5xx response. Throwing from an async handler is forwarded automatically only by Express 5.
