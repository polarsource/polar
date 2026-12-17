import type { NextConfig } from 'next'

const nextConfig: NextConfig = {
  // Keep Next from writing its own AGENTS.md / CLAUDE.md into the app
  agentRules: false,
  devIndicators: false,
  transpilePackages: ['@polar-sh/orbit'],
}

export default nextConfig
