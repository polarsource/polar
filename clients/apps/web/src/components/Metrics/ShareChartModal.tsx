import { ParsedMetricsResponse } from '@/hooks/queries/metrics'
import { schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import * as Sentry from '@sentry/nextjs'
import {
  type Context,
  createContext,
  destroyContext,
  domToBlob,
} from 'modern-screenshot'
import { useEffect, useRef, useState } from 'react'
import LogoType from '../Brand/logos/LogoType'
import { toast } from '../Toast/use-toast'
import MetricChartBox from './MetricChartBox'
import {
  SHARE_FILE_NAME,
  canShareFile,
  downloadFile,
  isAbortError,
  waitForChart,
} from './shareChartImage'

const CAPTURE_SCALE = 3

interface ShareChartModalProps {
  metric: keyof schemas['Metrics']
  interval: schemas['TimeInterval']
  data: ParsedMetricsResponse
  previousData?: ParsedMetricsResponse
  context?: string
}

export const ShareChartModal = ({
  metric,
  interval,
  data,
  previousData,
  context,
}: ShareChartModalProps) => {
  const chartRef = useRef<HTMLDivElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const [preview, setPreview] = useState({ scale: 1, height: 0 })
  const [pendingAction, setPendingAction] = useState<
    'copy' | 'download' | null
  >(null)
  const contextRef = useRef<Promise<Context<HTMLDivElement>> | null>(null)
  const renderQueueRef = useRef<Promise<unknown>>(Promise.resolve())
  const latestFileRef = useRef<File | null>(null)

  useEffect(() => {
    const container = containerRef.current
    const card = chartRef.current

    if (!container || !card) return

    const observer = new ResizeObserver(() => {
      setPreview({
        scale: Math.min(1, container.clientWidth / card.offsetWidth),
        height: card.offsetHeight,
      })
    })

    observer.observe(container)
    observer.observe(card)

    return () => observer.disconnect()
  }, [])

  const isScaled = preview.scale < 1

  const renderImage = () => {
    const card = chartRef.current

    if (!card) return Promise.reject(new Error('Chart card is not mounted'))

    contextRef.current ??= createContext(card, {
      scale: CAPTURE_SCALE,
      width: card.offsetWidth,
      height: card.offsetHeight,
      type: 'image/png',
      style: { transform: 'none', borderRadius: '0px', border: 'none' },
    })

    const context = contextRef.current
    const render = renderQueueRef.current
      .then(() => waitForChart(card))
      .then(() => context)
      .then((readyContext) => domToBlob(readyContext))
      .then((blob) => {
        latestFileRef.current = new File([blob], SHARE_FILE_NAME, {
          type: 'image/png',
        })
        return blob
      })

    renderQueueRef.current = render.catch(() => {
      if (contextRef.current === context) contextRef.current = null
    })

    return render
  }

  useEffect(() => {
    latestFileRef.current = null
    renderImage().catch(() => undefined)
  }, [data, previousData, metric, interval])

  useEffect(
    () => () => {
      contextRef.current?.then(destroyContext, () => undefined)
      contextRef.current = null
    },
    [],
  )

  const reportFailure = (error: unknown) => {
    Sentry.captureException(error)
    toast({
      title: 'Could not export chart',
      description: 'Something went wrong while creating the image. Try again.',
      variant: 'error',
    })
  }

  const copyToClipboard = async () => {
    const image = renderImage()
    setPendingAction('copy')

    try {
      await navigator.clipboard.write([
        new ClipboardItem({ 'image/png': image }),
      ])
      toast({
        title: 'Copied to Clipboard',
        description: 'Chart image copied to clipboard',
      })
    } catch (error) {
      reportFailure(error)
    } finally {
      setPendingAction(null)
    }
  }

  const shareImage = async (file: File) => {
    const share = navigator.share({ files: [file] })
    setPendingAction('download')

    try {
      await share
    } catch (error) {
      if (!isAbortError(error)) reportFailure(error)
    } finally {
      setPendingAction(null)
    }
  }

  const downloadImage = async () => {
    const cachedFile = latestFileRef.current
    if (cachedFile && canShareFile(cachedFile)) return shareImage(cachedFile)

    setPendingAction('download')

    try {
      const blob = await renderImage()
      downloadFile(new File([blob], SHARE_FILE_NAME, { type: 'image/png' }))
      toast({
        title: 'Downloaded Image',
        description: 'Chart image downloaded',
      })
    } catch (error) {
      reportFailure(error)
    } finally {
      setPendingAction(null)
    }
  }

  return (
    <div className="relative flex w-full max-w-4xl flex-col items-center justify-center overflow-y-auto p-6 md:p-16">
      <div
        ref={containerRef}
        className="flex flex-col items-start gap-8 max-md:w-full"
      >
        <div
          className="max-md:w-full max-md:overflow-x-clip"
          style={
            isScaled ? { height: preview.height * preview.scale } : undefined
          }
        >
          <div
            ref={chartRef}
            className="dark:bg-polar-950 flex w-full max-w-4xl flex-col items-center justify-center gap-12 rounded-4xl bg-blue-50 p-12 max-md:min-w-[672px]"
            style={{
              backgroundImage:
                'url(/assets/landing/company/Polar_Flow_03_No_Logo.jpg)',
              backgroundSize: 'auto 120%',
              backgroundPosition: 'center',
              backgroundRepeat: 'no-repeat',
              transform: isScaled ? `scale(${preview.scale})` : undefined,
              transformOrigin: 'top left',
            }}
          >
            <MetricChartBox
              className="dark:border-polar-700 dark:bg-polar-900 rounded-3xl border border-transparent bg-white p-8 shadow-xs"
              data={data}
              previousData={previousData}
              interval={interval}
              metric={metric}
              context={context}
              shareable={false}
              exportable={false}
              height={200}
              width={560}
              simple
              animated={false}
              chartType="line"
            />
            <LogoType className="text-white dark:text-white" height={32} />
          </div>
        </div>
        <div className="flex w-full flex-col items-start gap-4 md:flex-row md:items-center md:justify-end md:gap-6">
          <div className="flex w-full flex-row gap-2 md:w-auto">
            <Button
              fullWidth
              variant="ghost"
              loading={pendingAction === 'copy'}
              disabled={pendingAction !== null}
              onClick={copyToClipboard}
            >
              Copy
            </Button>
            <Button
              fullWidth
              loading={pendingAction === 'download'}
              disabled={pendingAction !== null}
              onClick={downloadImage}
            >
              Download
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}
