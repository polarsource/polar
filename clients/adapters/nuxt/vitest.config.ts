import { createRequire } from 'node:module'
import { defineConfig } from 'vitest/config'

// Use the h3 entry point provided to server handlers by Nuxt's Nitro builder.
const require = createRequire(import.meta.url)
const nuxtPkg = require.resolve('nuxt/package.json')
const h3Entry = createRequire(nuxtPkg).resolve('@nuxt/nitro-server/h3')

export default defineConfig({
  test: { environment: 'node' },
  resolve: { alias: { h3: h3Entry } },
})
