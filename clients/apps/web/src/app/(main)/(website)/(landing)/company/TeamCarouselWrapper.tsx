'use client'

import dynamic from 'next/dynamic'

const TeamFlipbook = dynamic(
  () => import('./TeamFlipbook').then((m) => m.TeamFlipbook),
  {
    ssr: false,
    loading: () => <div className="absolute inset-0 bg-black" />,
  },
)

export function TeamCarouselWrapper() {
  return <TeamFlipbook />
}
