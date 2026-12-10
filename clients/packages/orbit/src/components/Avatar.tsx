'use client'

import { ComponentProps, useCallback, useState } from 'react'
import { twMerge } from 'tailwind-merge'

export interface AvatarProps {
  name: string | null | undefined
  avatar_url: string | null
  className?: string
  height?: number | undefined
  width?: number | undefined
  loading?: React.ImgHTMLAttributes<HTMLImageElement>['loading']
  CustomImageComponent?: React.ElementType
}

const AvatarComponent = ({
  name,
  avatar_url,
  className,
  height,
  width,
  loading = 'eager',
  CustomImageComponent,
}: AvatarProps) => {
  const initials = getInitials(name)

  // We render the image with opacity: 0 until it's successfully loaded.
  // Not doing so can result in a flash of the `alt` text when a 404
  // is returned from browser cache.
  const [hasLoaded, setHasLoaded] = useState(false)
  const [showInitials, setShowInitials] = useState(avatar_url === null)

  const onLoad = useCallback(() => {
    setHasLoaded(true)
    setShowInitials(false)
  }, [setHasLoaded, setShowInitials])

  const onError = useCallback(() => {
    setShowInitials(true)
    setHasLoaded(true)
  }, [setHasLoaded, setShowInitials])

  // Callback ref to catch images that settled before React attached its
  // listeners (browser cache, or a failure before hydration). `complete` is
  // also true for broken images, so it alone doesn't mean success.
  const imgRef = useCallback(
    (node: HTMLImageElement | null) => {
      if (!node || !node.complete) {
        return
      }
      if (node.naturalWidth > 0) {
        onLoad()
      } else {
        // Some browsers report naturalWidth 0 for SVGs without intrinsic size
        node.decode().then(onLoad, onError)
      }
    },
    [onLoad, onError],
  )

  const ImageElement = CustomImageComponent || 'img'

  return (
    <div
      className={twMerge(
        'dark:bg-polar-900 dark:border-polar-700 dark:text-polar-500 relative z-2 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gray-50 font-sans text-[10px] text-gray-700',
        className,
      )}
    >
      <span className="absolute inset-0 z-2 rounded-full ring ring-black/10 ring-inset dark:ring-white/10"></span>
      {!avatar_url || showInitials ? (
        <div className="absolute inset-0 flex items-center justify-center bg-transparent">
          <span>{initials}</span>
        </div>
      ) : (
        <>
          <ImageElement
            ref={imgRef}
            alt={name ?? ''}
            src={avatar_url}
            height={height}
            width={width}
            loading={loading}
            onLoad={onLoad}
            onError={onError}
            className={twMerge(
              'z-1 aspect-square rounded-full object-cover',
              hasLoaded ? 'opacity-100' : 'opacity-0',
            )}
          />
        </>
      )}
    </div>
  )
}

export const Avatar = (props: ComponentProps<typeof AvatarComponent>) => {
  return <AvatarComponent {...props} key={props.avatar_url} />
}

const getInitials = (fullName: string | null | undefined) => {
  if (!fullName) {
    return ''
  }
  const allNames = fullName
    .split('@')[0] // In case it's passed an email
    .replace(/[^a-zA-Z ]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .split(' ')
  const initials = allNames.reduce((acc, curr, index) => {
    if (index === 0 || index === allNames.length - 1) {
      acc = `${acc}${curr.charAt(0).toUpperCase()}`
    }
    return acc
  }, '')
  return initials
}
