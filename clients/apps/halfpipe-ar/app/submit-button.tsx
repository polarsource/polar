'use client'

import type { ReactNode } from 'react'
import { useFormStatus } from 'react-dom'

export function SubmitButton({
  children,
  className,
  disabled,
}: {
  children: ReactNode
  className?: string
  disabled?: boolean
}) {
  const { pending } = useFormStatus()
  return (
    <button
      type="submit"
      className={className}
      disabled={disabled || pending}
      aria-busy={pending}
    >
      {children}
    </button>
  )
}
