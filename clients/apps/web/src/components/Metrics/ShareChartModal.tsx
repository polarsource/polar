import { ParsedMetricsResponse } from '@/hooks/queries/metrics'
import { schemas } from '@polar-sh/client'
import { Button } from '@polar-sh/orbit'
import * as Sentry from '@sentry/nextjs'
import { useEffect, useEffectEvent, useRef, useState } from 'react'
import LogoType from '../Brand/logos/LogoType'
import { toast } from '../Toast/use-toast'
import MetricChartBox from './MetricChartBox'
import {
  SHARE_FILE_NAME,
  canShareFile,
  downloadFile,
  isAbortError,
} from './shareChartImage'
import { useShareChartImage } from './useShareChartImage'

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
  const { renderImage, invalidateImage, getCachedImage, refreshIfResized } =
    useShareChartImage(chartRef)
  const onCardResize = useEffectEvent(refreshIfResized)
  const onChartChange = useEffectEvent(invalidateImage)

  useEffect(() => {
    const container = containerRef.current
    const card = chartRef.current

    if (!container || !card) return

    const observer = new ResizeObserver(() => {
      setPreview({
        scale: Math.min(1, container.clientWidth / card.offsetWidth),
        height: card.offsetHeight,
      })
      onCardResize()
    })

    observer.observe(container)
    observer.observe(card)

    return () => observer.disconnect()
  }, [])

  const isScaled = preview.scale < 1

  useEffect(() => {
    onChartChange()
  }, [data, previousData, metric, interval])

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
    const cachedFile = getCachedImage()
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
        className="flex w-full flex-col items-start gap-8"
      >
        <div
          className="w-full overflow-x-clip"
          style={
            isScaled ? { height: preview.height * preview.scale } : undefined
          }
        >
          <div
            ref={chartRef}
            className="dark:bg-polar-950 flex w-fit flex-col items-center justify-center gap-12 rounded-4xl bg-blue-50 p-12"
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
              interactive={false}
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
