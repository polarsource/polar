import type { NextConfig } from 'next'

const nextConfig: NextConfig = {
  // Keep Next from writing its own AGENTS.md / CLAUDE.md into the app
  agentRules: false,
}

export default nextConfig
