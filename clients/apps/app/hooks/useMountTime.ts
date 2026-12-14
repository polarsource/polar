import { useState } from 'react'

export const useMountTime = () => {
  const [mountTime] = useState(() => new Date())
  return mountTime
}
