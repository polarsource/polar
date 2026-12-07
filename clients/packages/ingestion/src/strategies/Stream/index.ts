import * as Schema from 'effect/Schema'
import {
  IngestionStrategy,
  type IngestionStrategyContext,
  type IngestionStrategyCustomer,
  type IngestionStrategyExternalCustomer,
} from '../../strategy'

export const StreamStrategyContext = Schema.toStandardSchemaV1(
  Schema.Struct({
    bytes: Schema.Finite,
    strategy: Schema.Literal('Stream'),
  }),
)

export type StreamStrategyContext = IngestionStrategyContext &
  typeof StreamStrategyContext.Type

/**
 * Pass it to `pipeThrough()` for a web stream, or to `pipeline()` as a step for a Node stream.
 */
export type StreamStrategyMeter<TChunk = Uint8Array> = ((
  source: AsyncIterable<TChunk>,
) => AsyncGenerator<TChunk>) & {
  readable: ReadableStream<TChunk>
  writable: WritableStream<TChunk>
  /** Resolves once the stream has ended and its event has been handed to Polar. */
  done: Promise<void>
}

const encoder = new TextEncoder()

const byteLength = (chunk: unknown) => {
  if (typeof chunk === 'string') {
    return encoder.encode(chunk).byteLength
  }

  if (ArrayBuffer.isView(chunk) || chunk instanceof ArrayBuffer) {
    return chunk.byteLength
  }

  return 0
}

export class StreamStrategy<TChunk = Uint8Array> extends IngestionStrategy<
  StreamStrategyContext,
  StreamStrategyMeter<TChunk>
> {
  constructor(stream?: never) {
    super()

    if (stream !== undefined) {
      throw new TypeError(
        'StreamStrategy no longer takes a stream. Pipe the stream through client() instead: stream.pipeThrough(strategy.client(customer))',
      )
    }
  }

  public client(
    customer: IngestionStrategyCustomer | IngestionStrategyExternalCustomer,
  ): StreamStrategyMeter<TChunk> {
    const execute = this.createExecutionHandler()
    let bytes = 0
    let resolveDone: (ingested?: Promise<void>) => void
    const done = new Promise<void>((resolve) => {
      resolveDone = resolve
    })

    // Runs once, whether the stream finished or was cut short
    const end = () => {
      resolveDone(
        bytes > 0
          ? execute({ bytes, strategy: 'Stream' }, customer)
          : undefined,
      )
    }

    // cancel() is missing from TypeScript's Transformer type
    const transformer: Transformer<TChunk, TChunk> & { cancel: () => void } = {
      transform(chunk, controller) {
        bytes += byteLength(chunk)
        controller.enqueue(chunk)
      },
      flush: end,
      cancel: end,
    }
    const { readable, writable } = new TransformStream<TChunk, TChunk>(
      transformer,
    )

    // Node's pipeline() takes an async generator as a step, pipeThrough() takes the pair
    async function* meter(source: AsyncIterable<TChunk>) {
      try {
        for await (const chunk of source) {
          bytes += byteLength(chunk)
          yield chunk
        }
      } finally {
        end()
      }
    }

    return Object.assign(meter, { readable, writable, done })
  }
}
