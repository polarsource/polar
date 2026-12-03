import path from 'node:path'
import type { NextConfig } from 'next'

const nextConfig: NextConfig = {
  // @polar-sh/sdk links to the generated SDK in sdk/typescript, outside clients/
  turbopack: { root: path.join(import.meta.dirname, '../../..') },
}

export default nextConfig
