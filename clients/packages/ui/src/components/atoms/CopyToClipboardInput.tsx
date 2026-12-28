import { Check, CircleAlert, Copy } from '@polar-sh/orbit/icons'
import { useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { Button } from '@polar-sh/orbit'
import { Input } from '@polar-sh/orbit'

const CopyToClipboardInput = ({
  value,
  onCopy,
  buttonLabel,
  copyFailedLabel = 'Copy failed',
  disabled = false,
  className = '',
  variant = 'default',
  ariaLabel,
}: {
  value: string
  onCopy?: () => void
  buttonLabel?: string
  copyFailedLabel?: string
  disabled?: boolean
  className?: string
  variant?: 'default' | 'mono'
  ariaLabel?: string
}) => {
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>(
    'idle',
  )

  const copyToClipboard = async () => {
    let copied: boolean
    try {
      await navigator.clipboard.writeText(value ?? '')
      copied = true
    } catch {
      copied = false
    }

    setCopyState(copied ? 'copied' : 'failed')

    if (copied) {
      onCopy?.()
    }

    setTimeout(() => {
      setCopyState('idle')
    }, 2000)
  }

  return (
    <div
      className={twMerge(
        'dark:border-polar-700 dark:bg-polar-800 flex w-full flex-row items-center overflow-hidden rounded-xl border bg-white shadow-xs has-[input:focus]:border-gray-400 has-[input:focus]:ring-[3px] has-[input:focus]:ring-gray-400/20 dark:has-[input:focus]:border-polar-500/70 dark:has-[input:focus]:ring-polar-500/20',
        className,
      )}
    >
      <Input
        className={twMerge(
          'dark:text-polar-400 w-full grow border-none bg-transparent pr-1 text-gray-600 shadow-none focus:ring-0 focus-visible:ring-0 focus-visible:ring-offset-0 dark:bg-transparent',
          variant === 'mono' ? 'font-mono text-[13px] md:text-[13px]' : '',
        )}
        value={value ?? ''}
        readOnly={true}
        aria-label={ariaLabel}
      />
      {!disabled &&
        (buttonLabel ? (
          <Button
            className="mr-1 text-xs"
            type="button"
            size="sm"
            variant="ghost"
            onClick={copyToClipboard}
          >
            {copyState === 'copied' ? (
              <Check className="text-sm" fontSize="inherit" />
            ) : copyState === 'failed' ? (
              copyFailedLabel
            ) : (
              buttonLabel
            )}
          </Button>
        ) : (
          <button
            className="dark:text-polar-400 dark:hover:bg-polar-700 mr-1 flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-[7px] text-gray-500 transition-colors hover:bg-gray-100 hover:text-gray-950 focus-visible:ring-2 focus-visible:ring-gray-400/40 focus-visible:outline-none dark:hover:text-white"
            type="button"
            onClick={copyToClipboard}
            aria-label={
              copyState === 'copied'
                ? 'Copied'
                : copyState === 'failed'
                  ? copyFailedLabel
                  : 'Copy'
            }
            title={copyState === 'failed' ? copyFailedLabel : undefined}
          >
            {copyState === 'copied' ? (
              <Check className="h-4 w-4" />
            ) : copyState === 'failed' ? (
              <CircleAlert className="h-4 w-4" />
            ) : (
              <Copy className="h-4 w-4" />
            )}
          </button>
        ))}
    </div>
  )
}

export default CopyToClipboardInput
