export const SHARE_FILE_NAME = 'polar-chart.png'

const CHART_SELECTOR =
  '.recharts-line-curve, .recharts-area-curve, .recharts-bar-rectangle'
const CHART_TIMEOUT_MS = 5000

export const waitForChart = (card: HTMLElement) =>
  new Promise<void>((resolve) => {
    if (card.querySelector(CHART_SELECTOR)) return resolve()

    const observer = new MutationObserver(() => {
      if (card.querySelector(CHART_SELECTOR)) done()
    })
    const timeout = setTimeout(done, CHART_TIMEOUT_MS)

    function done() {
      observer.disconnect()
      clearTimeout(timeout)
      requestAnimationFrame(() => resolve())
    }

    observer.observe(card, { childList: true, subtree: true })
  })

export const canShareFile = (file: File) =>
  window.matchMedia('(pointer: coarse)').matches &&
  (navigator.canShare?.({ files: [file] }) ?? false)

export const downloadFile = (file: File) => {
  const objectUrl = URL.createObjectURL(file)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = file.name
  link.click()
  setTimeout(() => URL.revokeObjectURL(objectUrl), 10_000)
}

export const isAbortError = (error: unknown) =>
  error instanceof DOMException && error.name === 'AbortError'
