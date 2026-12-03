import path from 'node:path'
import type { NextConfig } from 'next'

const nextConfig: NextConfig = {
  // The SDK is linked from sdk/typescript, outside the clients workspace
  turbopack: { root: path.resolve(import.meta.dirname, '../../..') },
}

export default nextConfig
