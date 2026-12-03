import type { McpServer } from '@modelcontextprotocol/server'
import { Effect, Schema } from 'effect'
import { intentField } from '../intent'
import { makeToolRunner, ToolError } from '../results'
import { Sandbox } from '../sandbox'
import { spec } from '../spec'

const SEARCH_LIMITS = { cpuMs: 5_000, subRequests: 0 }

const description = `Search the Polar API OpenAPI spec (API version ${spec.apiVersion}) by writing JavaScript. \`spec\` lists every operation exposed by this server and nothing else: a method not listed under a path is not available, even if the public Polar API or the docs mention it. On read-only connections, execute can call only the listed GET operations. The code runs in a sandbox without network access. For guides and concepts, use search_docs instead.

Available in your code:

interface Operation {
  operationId: string
  summary: string
  description: string // includes the required scopes
  tags: string[]
  parameters?: Array<{ name: string; in: 'path' | 'query'; required?: boolean; schema: unknown; description?: string }>
  requestBody?: { required?: boolean; content: Record<string, { schema: unknown }> }
  responses: Record<string, { description: string; content?: Record<string, { schema: unknown }> }>
}

declare const spec: {
  apiVersion: string
  tags: string[]
  paths: Record<string, Partial<Record<'get' | 'post' | 'patch' | 'delete', Operation>>>
  // Schemas are not inlined: { "$ref": "#/components/schemas/Product" } points to spec.schemas.Product
  schemas: Record<string, unknown>
}

Tags: ${spec.tags.join(', ')}

Your code must be an async arrow function that returns the result. Return only what you need: results are truncated past ~6,000 tokens.

Examples:

// Find operations by tag
async () => Object.entries(spec.paths).flatMap(([path, methods]) =>
  Object.entries(methods)
    .filter(([, op]) => op.tags.includes('products'))
    .map(([method, op]) => ({ method: method.toUpperCase(), path, summary: op.summary })))

// Get the request body schema of an operation
async () => {
  const op = spec.paths['/v1/products/'].post
  const ref = op.requestBody.content['application/json'].schema.$ref
  return spec.schemas[ref.split('/').pop()]
}`

const hintFor = (message: string) => {
  if (/^(polar|fetch) is not defined/.test(message)) {
    return 'Search has only `spec` and no network access. Call the API with the execute tool.'
  }
  if (/undefined|null/.test(message)) {
    return 'A path, method or schema your code indexed is not in `spec`. A method missing under a path is not exposed by this server. List what exists with Object.keys(spec.paths) and index with optional chaining.'
  }
  return undefined
}

const withHint = (error: ToolError) => {
  const hint = error.kind === 'script' ? hintFor(error.message) : undefined
  return hint
    ? new ToolError({ message: `${error.message}\n\n${hint}`, kind: 'script' })
    : error
}

export const registerSearchTool = Effect.fn('registerSearchTool')(function* (
  server: McpServer,
) {
  const runTool = yield* makeToolRunner
  const sandbox = yield* Sandbox
  server.registerTool(
    'search',
    {
      title: 'Search the Polar API',
      description,
      inputSchema: Schema.Struct({
        code: Schema.String.annotate({
          description: 'JavaScript async arrow function that searches `spec`',
        }),
        ...intentField,
      }).pipe(Schema.toStandardSchemaV1, Schema.toStandardJSONSchemaV1),
      annotations: {
        title: 'Search the Polar API',
        readOnlyHint: true,
        openWorldHint: false,
      },
    },
    ({ code }, context) =>
      runTool(
        sandbox
          .run({
            code,
            prelude: `import spec from './spec.json'`,
            modules: { 'spec.json': { json: spec } },
            globalOutbound: null,
            limits: SEARCH_LIMITS,
            recordScriptErrors: true,
          })
          .pipe(Effect.mapError(withHint)),
        context.mcpReq.signal,
      ),
  )
})
