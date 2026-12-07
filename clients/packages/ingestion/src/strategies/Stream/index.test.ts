import { Duplex, Readable, Writable } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import { describe, expect, it, vi } from 'vitest'

import {
  StreamStrategy,
  StreamStrategyContext,
  type StreamStrategyMeter,
} from '.'
import { Ingestion } from '../../ingestion'

const trackStreams = <TChunk = Uint8Array>() => {
  const strategy = Ingestion()
    .strategy(new StreamStrategy<TChunk>())
    .ingest('stream-bytes')
  const ingest = vi
    .spyOn(strategy.polarClient!.events, 'ingest')
    .mockResolvedValue({ inserted: 1 })

  return { strategy, ingest }
}

const sentEvents = (ingest: ReturnType<typeof trackStreams>['ingest']) =>
  ingest.mock.calls.flatMap(([{ events }]) => events)

const streamOf = <TChunk>(chunks: TChunk[], error?: Error) => {
  const remaining = [...chunks]

  return new ReadableStream<TChunk>({
    pull(controller) {
      if (remaining.length > 0) {
        controller.enqueue(remaining.shift()!)
      } else if (error) {
        controller.error(error)
      } else {
        controller.close()
      }
    },
  })
}

const chunksOf = (...sizes: number[]) =>
  streamOf(sizes.map((size) => new Uint8Array(size)))

// This package type-checks with the DOM lib, whose stream types differ from Node's
const nodeDuplex = (meter: StreamStrategyMeter) =>
  Duplex.fromWeb(meter as Parameters<typeof Duplex.fromWeb>[0])

describe('StreamStrategy', () => {
  it('should send metadata that StreamStrategyContext accepts', async () => {
    const { strategy, ingest } = trackStreams()
    const meter = strategy.client({ customerId: 'alice' })

    await new Response(chunksOf(5).pipeThrough(meter)).arrayBuffer()
    await meter.done

    const [{ metadata }] = sentEvents(ingest)
    expect(await StreamStrategyContext['~standard'].validate(metadata)).toEqual(
      { value: metadata },
    )
  })

  it('should pass the data through and send its size when the stream is read to the end', async () => {
    const { strategy, ingest } = trackStreams()
    const meter = strategy.client({ customerId: 'alice' })

    const body = await new Response(
      chunksOf(150, 50).pipeThrough(meter),
    ).arrayBuffer()
    await meter.done

    expect(body.byteLength).toBe(200)
    expect(sentEvents(ingest)).toEqual([
      {
        customer_id: 'alice',
        name: 'stream-bytes',
        metadata: { bytes: 200, strategy: 'Stream' },
      },
    ])
  })

  it('should bill each customer for their own stream', async () => {
    const { strategy, ingest } = trackStreams()
    const alice = strategy.client({ customerId: 'alice' })
    const bob = strategy.client({ customerId: 'bob' })

    await Promise.all([
      new Response(chunksOf(10).pipeThrough(alice)).arrayBuffer(),
      new Response(chunksOf(20, 20).pipeThrough(bob)).arrayBuffer(),
    ])
    await Promise.all([alice.done, bob.done])

    expect(sentEvents(ingest)).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          customer_id: 'alice',
          metadata: { bytes: 10, strategy: 'Stream' },
        }),
        expect.objectContaining({
          customer_id: 'bob',
          metadata: { bytes: 40, strategy: 'Stream' },
        }),
      ]),
    )
  })

  it('should send the bytes read so far when the reader cancels', async () => {
    const { strategy, ingest } = trackStreams()
    const meter = strategy.client({ customerId: 'alice' })
    const sizes = Array.from({ length: 100 }, () => 1000)

    const reader = chunksOf(...sizes)
      .pipeThrough(meter)
      .getReader()
    await reader.read()
    await reader.cancel()
    await meter.done

    const [{ metadata }] = sentEvents(ingest)
    expect(metadata?.bytes).toBeGreaterThanOrEqual(1000)
    expect(metadata?.bytes).toBeLessThan(10_000)
  })

  it('should send the bytes read so far when the source fails', async () => {
    const { strategy, ingest } = trackStreams()
    const meter = strategy.client({ customerId: 'alice' })
    const source = streamOf([new Uint8Array(100)], new Error('disk failed'))

    await expect(
      new Response(source.pipeThrough(meter)).arrayBuffer(),
    ).rejects.toThrow('disk failed')
    await meter.done

    expect(sentEvents(ingest)[0].metadata).toEqual({
      bytes: 100,
      strategy: 'Stream',
    })
  })

  it('should send the bytes written when it is written to instead of piped', async () => {
    const { strategy, ingest } = trackStreams()
    const meter = strategy.client({ customerId: 'alice' })

    const written = meter.readable.pipeTo(new WritableStream())
    const writer = meter.writable.getWriter()
    await writer.write(new Uint8Array(100))
    await writer.write(new Uint8Array(23))
    await writer.close()
    await written
    await meter.done

    expect(sentEvents(ingest)[0].metadata).toMatchObject({ bytes: 123 })
  })

  it('should count bytes, not characters, for string chunks', async () => {
    const text = 'héllo wörld ✓'
    const { strategy, ingest } = trackStreams<string>()
    const meter = strategy.client({ customerId: 'alice' })

    await streamOf([text]).pipeThrough(meter).pipeTo(new WritableStream())
    await meter.done

    expect(sentEvents(ingest)[0].metadata).toMatchObject({
      bytes: Buffer.byteLength(text),
    })
  })

  it('should send nothing for a stream that carried no bytes', async () => {
    const { strategy, ingest } = trackStreams()
    const meter = strategy.client({ customerId: 'alice' })

    await new Response(chunksOf().pipeThrough(meter)).arrayBuffer()
    await meter.done

    expect(ingest).not.toHaveBeenCalled()
  })

  it('should work as a step in a Node pipeline', async () => {
    const { strategy, ingest } = trackStreams()
    const meter = strategy.client({ customerId: 'alice' })
    const received: Buffer[] = []

    await pipeline(
      Readable.from([Buffer.alloc(150), Buffer.alloc(50)]),
      nodeDuplex(meter),
      new Writable({
        write(chunk, _encoding, callback) {
          received.push(chunk)
          callback()
        },
      }),
    )
    await meter.done

    expect(Buffer.concat(received).byteLength).toBe(200)
    expect(sentEvents(ingest)[0].metadata).toMatchObject({ bytes: 200 })
  })

  it('should send the bytes read so far when a Node pipeline is destroyed', async () => {
    const { strategy, ingest } = trackStreams()
    const meter = strategy.client({ customerId: 'alice' })
    const chunks = Array.from({ length: 100 }, () => Buffer.alloc(1000))
    const destination = new Writable({
      write() {
        this.destroy(new Error('client went away'))
      },
    })

    await expect(
      pipeline(Readable.from(chunks), nodeDuplex(meter), destination),
    ).rejects.toThrow('client went away')
    await meter.done

    const [{ metadata }] = sentEvents(ingest)
    expect(metadata?.bytes).toBeGreaterThanOrEqual(1000)
    expect(metadata?.bytes).toBeLessThan(100_000)
  })

  it('should log a failed ingest instead of rejecting', async () => {
    const { strategy, ingest } = trackStreams()
    ingest.mockRejectedValue(new Error('Polar is down'))
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    const meter = strategy.client({ customerId: 'alice' })

    await new Response(chunksOf(5).pipeThrough(meter)).arrayBuffer()
    await meter.done

    expect(consoleError).toHaveBeenCalledTimes(1)
  })

  it('should explain the new usage when it is given a stream', () => {
    const construct = StreamStrategy as unknown as new (
      stream: Readable,
    ) => StreamStrategy

    expect(() => new construct(Readable.from([]))).toThrow('pipeThrough')
  })
})
