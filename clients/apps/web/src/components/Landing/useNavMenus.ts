import { useEffect, useRef, useState } from 'react'

/** How long the pointer rests on a name before its menu opens, so crossing the bar opens nothing. */
const INTENT = 90

/** Which menu of the bar is open, and what opens and closes it. */
export const useNavMenus = () => {
  const [openId, setOpenId] = useState<string | null>(null)
  /** Following a link takes the menu away at once, before the page turns under it. */
  const [followed, setFollowed] = useState(false)
  const nav = useRef<HTMLDivElement>(null)
  const timer = useRef<number>(undefined)

  const show = (id: string | null) => {
    window.clearTimeout(timer.current)
    setFollowed(false)
    setOpenId(id)
  }

  const rest = (id: string) => {
    window.clearTimeout(timer.current)
    if (openId) show(id)
    else timer.current = window.setTimeout(() => show(id), INTENT)
  }

  const follow = () => {
    window.clearTimeout(timer.current)
    setFollowed(true)
    setOpenId(null)
  }

  useEffect(() => () => window.clearTimeout(timer.current), [])

  useEffect(() => {
    if (!openId) return
    const onPointerDown = ({ target }: PointerEvent) => {
      if (!nav.current?.contains(target as Node)) setOpenId(null)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [openId])

  return { nav, openId, followed, show, rest, follow }
}
