'use client'

import { useSyncExternalStore } from 'react'

const subscribe = () => () => {}

export const CopyrightYear = () =>
  useSyncExternalStore(
    subscribe,
    () => new Date().getFullYear(),
    () => null,
  )
