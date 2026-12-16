import CopyToClipboardInput from '@polar-sh/ui/components/atoms/CopyToClipboardInput'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const clipboardDescriptor = Object.getOwnPropertyDescriptor(
  navigator,
  'clipboard',
)

const mockWriteText = (writeText: () => Promise<void>) => {
  const copied: string[] = []
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: {
      writeText: (text: string) => {
        copied.push(text)
        return writeText()
      },
    },
  })
  return copied
}

const flushRejections = () =>
  act(() => new Promise<void>((resolve) => setImmediate(resolve)))

describe('CopyToClipboardInput', () => {
  const unhandledRejections: unknown[] = []
  const onUnhandledRejection = (reason: unknown) => {
    unhandledRejections.push(reason)
  }

  beforeEach(() => {
    unhandledRejections.length = 0
    process.on('unhandledRejection', onUnhandledRejection)
  })

  afterEach(() => {
    process.off('unhandledRejection', onUnhandledRejection)
    if (clipboardDescriptor) {
      Object.defineProperty(navigator, 'clipboard', clipboardDescriptor)
    } else {
      delete (navigator as { clipboard?: Clipboard }).clipboard
    }
  })

  it('copies the value and calls onCopy when the clipboard write succeeds', async () => {
    const copied = mockWriteText(() => Promise.resolve())
    const onCopy = vi.fn()

    render(<CopyToClipboardInput value="secret-key" onCopy={onCopy} />)
    fireEvent.click(screen.getByRole('button', { name: 'Copy' }))
    await flushRejections()

    expect(copied).toEqual(['secret-key'])
    expect(onCopy).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('button', { name: 'Copy' })).toBeNull()
  })

  it('shows copy failed when the browser denies clipboard access', async () => {
    const copied = mockWriteText(() =>
      Promise.reject(
        new DOMException(
          'The request is not allowed by the user agent or the platform in the current context, possibly because the user denied permission.',
          'NotAllowedError',
        ),
      ),
    )
    const onCopy = vi.fn()

    render(<CopyToClipboardInput value="secret-key" onCopy={onCopy} />)
    fireEvent.click(screen.getByRole('button', { name: 'Copy' }))
    await flushRejections()

    expect(copied).toEqual(['secret-key'])
    expect(unhandledRejections).toEqual([])
    expect(onCopy).not.toHaveBeenCalled()
    expect(
      screen.getByRole('button', { name: 'Copy failed' }),
    ).toBeInTheDocument()
  })

  it('shows copy failed when the clipboard API is unavailable', async () => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: undefined,
    })
    const onCopy = vi.fn()

    render(<CopyToClipboardInput value="secret-key" onCopy={onCopy} />)
    fireEvent.click(screen.getByRole('button', { name: 'Copy' }))
    await flushRejections()

    expect(unhandledRejections).toEqual([])
    expect(onCopy).not.toHaveBeenCalled()
    expect(
      screen.getByRole('button', { name: 'Copy failed' }),
    ).toBeInTheDocument()
  })

  it('shows the copy failed label on a labelled button', async () => {
    mockWriteText(() =>
      Promise.reject(new DOMException('Denied', 'NotAllowedError')),
    )

    render(<CopyToClipboardInput value="secret-key" buttonLabel="Copy key" />)
    fireEvent.click(screen.getByRole('button', { name: 'Copy key' }))
    await flushRejections()

    expect(
      screen.getByRole('button', { name: 'Copy failed' }),
    ).toHaveTextContent('Copy failed')
  })

  it('resets the copy failed label after a delay', async () => {
    vi.useFakeTimers()
    try {
      mockWriteText(() =>
        Promise.reject(new DOMException('Denied', 'NotAllowedError')),
      )

      render(
        <CopyToClipboardInput value="secret-key" copyFailedLabel="Échec" />,
      )
      fireEvent.click(screen.getByRole('button', { name: 'Copy' }))
      await act(() => vi.advanceTimersByTimeAsync(0))

      expect(screen.getByRole('button', { name: 'Échec' })).toBeInTheDocument()

      await act(() => vi.advanceTimersByTimeAsync(2000))

      expect(screen.getByRole('button', { name: 'Copy' })).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })
})
