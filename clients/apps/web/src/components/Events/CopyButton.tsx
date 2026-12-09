import { usePopupSide } from '@/components/Shared/PopupSide'
import { toast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import {
  Button,
  Text,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Check, Copy } from '@polar-sh/orbit/icons'
import { useEffect, useState } from 'react'

const COPIED_DURATION_MS = 1500

export const CopyButton = ({
  value,
  label = 'Copy',
}: {
  value: string
  label?: string
}) => {
  const [copied, setCopied] = useState(false)
  const safeCopy = useSafeCopy(toast)

  useEffect(() => {
    if (!copied) return
    const timeout = setTimeout(() => setCopied(false), COPIED_DURATION_MS)
    return () => clearTimeout(timeout)
  }, [copied])

  // Stays open after a click, to say it worked.
  const [hovered, setHovered] = useState(false)
  const popupSide = usePopupSide()

  return (
    <Tooltip open={hovered || copied} onOpenChange={setHovered}>
      <TooltipTrigger asChild>
        <Button
          size="icon"
          variant="ghost"
          className="h-6 w-6 [&_svg]:size-3!"
          aria-label={copied ? 'Copied' : label}
          onClick={async () => {
            await safeCopy(value)
            setCopied(true)
          }}
        >
          {copied ? (
            <Check className="dark:text-polar-500 text-gray-400" />
          ) : (
            <Copy />
          )}
        </Button>
      </TooltipTrigger>
      <TooltipContent side={popupSide ?? undefined} className="max-w-xs">
        {copied ? (
          <Text>Copied</Text>
        ) : (
          <Box flexDirection="column" minWidth={0}>
            <Text>{label}</Text>
            <Text
              fontFamily="mono"
              color="text-secondary"
              fontSize={1}
              lineHeight="snug"
              lineClamp={1}
            >
              {value}
            </Text>
          </Box>
        )}
      </TooltipContent>
    </Tooltip>
  )
}
