import {
  type Context,
  createContext,
  destroyContext,
  domToBlob,
} from 'modern-screenshot'
import { type RefObject, useEffect, useRef } from 'react'
import { SHARE_FILE_NAME, waitForChart } from './shareChartImage'

const CAPTURE_SCALE = 3

const measure = (card: HTMLElement) =>
  `${card.offsetWidth}x${card.offsetHeight}`

interface CaptureContext {
  size: string
  context: Promise<Context<HTMLDivElement>>
}

interface CapturedImage {
  size: string
  file: File
}

export const useShareChartImage = (
  chartRef: RefObject<HTMLDivElement | null>,
) => {
  const captureRef = useRef<CaptureContext | null>(null)
  const renderQueueRef = useRef<Promise<unknown>>(Promise.resolve())
  const latestImageRef = useRef<CapturedImage | null>(null)

  const getCaptureContext = (card: HTMLDivElement) => {
    const size = measure(card)
    const cached = captureRef.current

    if (cached?.size === size) return cached

    cached?.context.then(destroyContext, () => undefined)

    const capture = {
      size,
      context: createContext(card, {
        scale: CAPTURE_SCALE,
        width: card.offsetWidth,
        height: card.offsetHeight,
        type: 'image/png',
        style: { transform: 'none', borderRadius: '0px', border: 'none' },
      }),
    }
    captureRef.current = capture
    return capture
  }

  const renderImage = () => {
    const card = chartRef.current

    if (!card) return Promise.reject(new Error('Chart card is not mounted'))

    let capture: CaptureContext | null = null
    const render = renderQueueRef.current
      .then(() => waitForChart(card))
      .then(() => {
        capture = getCaptureContext(card)
        return capture.context
      })
      .then((context) => domToBlob(context))
      .then((blob) => {
        latestImageRef.current = {
          size: capture?.size ?? '',
          file: new File([blob], SHARE_FILE_NAME, { type: 'image/png' }),
        }
        return blob
      })

    renderQueueRef.current = render.catch(() => {
      if (capture && captureRef.current === capture) captureRef.current = null
    })

    return render
  }

  const invalidateImage = () => {
    latestImageRef.current = null
    renderImage().catch(() => undefined)
  }

  const getCachedImage = () => {
    const card = chartRef.current
    const cached = latestImageRef.current

    if (!card || !cached || cached.size !== measure(card)) return null
    return cached.file
  }

  const refreshIfResized = () => {
    const card = chartRef.current
    const cached = latestImageRef.current

    if (card && cached && cached.size !== measure(card)) invalidateImage()
  }

  useEffect(
    () => () => {
      captureRef.current?.context.then(destroyContext, () => undefined)
      captureRef.current = null
    },
    [],
  )

  return { renderImage, invalidateImage, getCachedImage, refreshIfResized }
}
