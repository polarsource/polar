'use client'

import { Modal, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { useEffect, useRef, useState } from 'react'

export const DisputeEvidenceText = ({
  title,
  text,
}: {
  title: string
  text: string
}) => {
  const textRef = useRef<HTMLDivElement>(null)
  const [isClamped, setIsClamped] = useState(false)
  const [isModalOpen, setIsModalOpen] = useState(false)

  useEffect(() => {
    const element = textRef.current
    if (!element) return

    const observer = new ResizeObserver(() => {
      setIsClamped(element.scrollHeight > element.clientHeight + 1)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [text])

  return (
    <>
      <div
        ref={textRef}
        className="line-clamp-4 text-sm wrap-break-word whitespace-pre-wrap"
      >
        {text}
      </div>
      {isClamped && (
        <button
          type="button"
          onClick={() => setIsModalOpen(true)}
          className="cursor-pointer self-start underline"
        >
          <Text fontSize={1} lineHeight="snug">
            Show more
          </Text>
        </button>
      )}
      <Modal
        title={title}
        isShown={isModalOpen}
        hide={() => setIsModalOpen(false)}
        modalContent={
          <Box padding="xl" overflowY="auto">
            <div className="wrap-break-word whitespace-pre-wrap">
              <Text>{text}</Text>
            </div>
          </Box>
        }
      />
    </>
  )
}
