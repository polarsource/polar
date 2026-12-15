import { Check } from '@polar-sh/orbit/icons'
import { useState } from 'react'
import { twMerge } from 'tailwind-merge'
import { Button } from '@polar-sh/orbit'
import { Input } from '@polar-sh/orbit'

const CopyToClipboardInput = ({
  value,
  onCopy,
  buttonLabel,
  disabled = false,
  className = '',
  variant = 'default',
  ariaLabel,
}: {
  value: string
  onCopy?: () => void
  buttonLabel?: string
  disabled?: boolean
  className?: string
  variant?: 'default' | 'mono'
  ariaLabel?: string
}) => {
  const [isCopied, setIsCopied] = useState(false)

  const copyToClipboard = () => {
    navigator.clipboard.writeText(value ?? '')

    if (onCopy) {
      onCopy()
    }

    setIsCopied(true)

    setTimeout(() => {
      setIsCopied(false)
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
          'dark:text-polar-400 w-full grow border-none bg-transparent text-gray-600 shadow-none focus:ring-0 focus-visible:ring-0 focus-visible:ring-offset-0 dark:bg-transparent',
          variant === 'mono' ? 'font-mono text-sm' : '',
        )}
        value={value ?? ''}
        readOnly={true}
        aria-label={ariaLabel}
      />
      {!disabled && (
        <Button
          className="mr-1 text-xs"
          type="button"
          size="sm"
          variant="ghost"
          onClick={copyToClipboard}
        >
          {isCopied ? (
            <Check className="text-sm" fontSize="inherit" />
          ) : (
            buttonLabel || 'Copy'
          )}
        </Button>
      )}
    </div>
  )
}

export default CopyToClipboardInput
