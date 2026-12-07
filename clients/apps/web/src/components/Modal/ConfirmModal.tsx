import { Button } from '@polar-sh/orbit'
import { Input } from '@polar-sh/orbit'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { MouseEvent, useCallback, useRef, useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Modal, type ModalProps } from '@polar-sh/orbit'

// Collapses runs of any Unicode whitespace (including non-breaking spaces,
// common in labels pasted from design tools) into a single regular space, so
// the confirmation text stays typeable on a regular keyboard.
const normalizeWhitespace = (value: string) =>
  value.replace(/\s+/gu, ' ').trim()

export interface ConfirmModalProps extends Omit<
  ModalProps,
  'title' | 'modalContent'
> {
  title: string
  headerTitle?: string
  description?: string
  body?: React.ReactNode
  destructive?: boolean
  destructiveText?: string
  confirmText?: string
  confirmPrompt?: string
  onConfirm: () => unknown
  onCancel?: () => void
}

export const ConfirmModal = ({
  title,
  headerTitle,
  description,
  body,
  destructive,
  destructiveText = 'Delete',
  confirmText = 'Confirm',
  confirmPrompt = undefined,
  onConfirm,
  onCancel,
  ...props
}: ConfirmModalProps) => {
  const [isConfirming, setIsConfirming] = useState(false)
  const isConfirmingRef = useRef(false)
  const form = useForm<{ prompt?: string }>({
    defaultValues: {
      prompt: '',
    },
  })
  const { control, handleSubmit, reset } = form
  const prompt = useWatch({ control, name: 'prompt' })
  const normalizedConfirmPrompt =
    confirmPrompt !== undefined ? normalizeWhitespace(confirmPrompt) : undefined

  const hide = useCallback(() => {
    if (isConfirmingRef.current) {
      return
    }
    props.hide()
  }, [props])

  const handleConfirm = useCallback(async () => {
    if (isConfirmingRef.current) {
      return
    }

    isConfirmingRef.current = true
    setIsConfirming(true)
    try {
      await onConfirm()
      reset()
      props.hide()
    } finally {
      isConfirmingRef.current = false
      setIsConfirming(false)
    }
  }, [onConfirm, props, reset])

  const handleCancel = useCallback(
    (e: MouseEvent<HTMLButtonElement>) => {
      e.preventDefault()
      if (isConfirmingRef.current) {
        return
      }
      reset()
      onCancel?.()
      props.hide()
    },
    [onCancel, props, reset],
  )

  const promptMismatch = normalizedConfirmPrompt
    ? normalizeWhitespace(prompt ?? '') !== normalizedConfirmPrompt
    : false

  return (
    <Modal
      title={headerTitle ?? title}
      className="md:min-w-[300px] lg:max-w-[600px]"
      {...props}
      hide={hide}
      modalContent={
        <div className="flex flex-col gap-y-4 p-8">
          <h3 className="text-xl font-medium">{title}</h3>
          {description && (
            <p className="dark:text-polar-400 max-w-full text-sm text-gray-500">
              {description}
            </p>
          )}
          {body}
          <Form {...form}>
            <form
              className="flex w-full flex-col gap-y-2"
              onSubmit={(e) => {
                e.stopPropagation()
                void handleSubmit(handleConfirm)(e)
              }}
            >
              {confirmPrompt && (
                <>
                  <p className="dark:text-polar-400 max-w-full text-sm text-gray-500">
                    Please enter &quot;{normalizedConfirmPrompt}&quot; to
                    confirm:
                  </p>
                  <FormField
                    control={control}
                    name="prompt"
                    rules={{
                      validate: (value) =>
                        normalizeWhitespace(value ?? '') ===
                          normalizedConfirmPrompt ||
                        'Please enter the exact text to confirm',
                    }}
                    render={({ field }) => {
                      return (
                        <FormItem>
                          <FormControl className="w-full">
                            <div className="flex w-full flex-row gap-2">
                              <Input
                                type="input"
                                required
                                placeholder={normalizedConfirmPrompt}
                                autoComplete="off"
                                disabled={isConfirming}
                                {...field}
                              />
                            </div>
                          </FormControl>
                          <FormMessage />
                        </FormItem>
                      )
                    }}
                  />
                </>
              )}
              <div className="flex flex-row-reverse gap-x-4 pt-2">
                <Button
                  type="submit"
                  variant={destructive ? 'destructive' : 'default'}
                  loading={isConfirming}
                  disabled={promptMismatch || isConfirming}
                >
                  {destructive ? destructiveText : confirmText}
                </Button>
                <Button
                  variant="ghost"
                  onClick={handleCancel}
                  disabled={isConfirming}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </Form>
        </div>
      }
    />
  )
}
