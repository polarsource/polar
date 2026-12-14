import { Effect, Schema } from 'effect'
import { HttpClient, HttpClientRequest, HttpClientResponse } from 'effect/http'
import { DocsError, type DocsPage, type DocsSearchResult } from '@/schemas/Docs'

export const DOCS_URL = 'https://polar.sh/docs'
export const DOCS_MCP_URL = `${DOCS_URL}/mcp`
const SEARCH_TOOL = 'search_polar'

const SearchResponse = Schema.Struct({
  result: Schema.optionalKey(
    Schema.Struct({
      content: Schema.Array(
        Schema.Struct({
          type: Schema.String,
          text: Schema.optionalKey(Schema.String),
        }),
      ),
      isError: Schema.optionalKey(Schema.Boolean),
    }),
  ),
  error: Schema.optionalKey(Schema.Struct({ message: Schema.String })),
})

const decodeResponse = Schema.decodeUnknownEffect(
  Schema.fromJsonString(SearchResponse),
)

const unavailable = (message: string) =>
  new DocsError({
    message: `Could not reach the Polar docs: ${message}`,
    hint: `Browse them at ${DOCS_URL}`,
  })

const pathOf = (url: URL) =>
  url.pathname.replace(/^\/(docs\/)?|\.mdx?$|\/$/g, '')

export const pagePath = (page: string) => {
  const url = URL.parse(page, `${DOCS_URL}/`)
  return url ? pathOf(url) : ''
}

const jsonRpcBody = (body: string) =>
  body.trimStart().startsWith('{')
    ? body
    : body
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice('data:'.length).trim())
        .join('')

export const parseResult = (text: string): DocsSearchResult => {
  const field = (name: string) =>
    text.match(new RegExp(`^${name}: (.*)$`, 'm'))?.[1]?.trim() ?? ''
  const content = text.match(/^Content: ([\s\S]*)$/m)?.[1]?.trim() ?? text
  const link = field('Link')
  const page = pagePath(field('Page') || link || '')
  return {
    title: field('Title') || page,
    page,
    url: link || `${DOCS_URL}/${page}`,
    content,
  }
}

export const searchDocs = (query: string) =>
  Effect.gen(function* () {
    const client = (yield* HttpClient.HttpClient).pipe(
      HttpClient.filterStatusOk,
    )
    const request = yield* HttpClientRequest.post(DOCS_MCP_URL).pipe(
      HttpClientRequest.setHeader(
        'accept',
        'application/json, text/event-stream',
      ),
      HttpClientRequest.bodyJson({
        jsonrpc: '2.0',
        id: 1,
        method: 'tools/call',
        params: { name: SEARCH_TOOL, arguments: { query } },
      }),
      Effect.mapError((error) => unavailable(String(error.reason))),
    )
    const body = yield* client.execute(request).pipe(
      Effect.flatMap((response) => response.text),
      Effect.mapError((error) => unavailable(error.message)),
    )
    const { result, error } = yield* decodeResponse(jsonRpcBody(body)).pipe(
      Effect.mapError(() => unavailable('unexpected response')),
    )
    const texts = (result?.content ?? []).flatMap(({ text }) =>
      text === undefined ? [] : [text],
    )
    if (error || !result || result.isError) {
      return yield* unavailable(error?.message ?? texts.join(' ').trim())
    }
    return texts.map(parseResult)
  })

export const readDocsPage = (page: string) =>
  Effect.gen(function* () {
    const parsed = URL.parse(page, `${DOCS_URL}/`)
    const path = parsed ? pathOf(parsed) : ''
    const url = new URL(`${path}.md`, `${DOCS_URL}/`)
    if (
      !path ||
      parsed?.origin !== new URL(DOCS_URL).origin ||
      !url.href.startsWith(`${DOCS_URL}/`)
    ) {
      return yield* new DocsError({
        message: `Not a Polar docs page: ${page}`,
        hint: 'Pass a page from `polar docs search`, e.g. features/checkout/links',
      })
    }
    const response = yield* (yield* HttpClient.HttpClient)
      .get(url)
      .pipe(Effect.mapError((error) => unavailable(error.message)))
    if (response.status === 404) {
      return yield* new DocsError({
        message: `No Polar docs page at ${path}`,
        hint: 'Find the page with `polar docs search <query>`',
      })
    }
    const markdown = yield* HttpClientResponse.filterStatusOk(response).pipe(
      Effect.flatMap((ok) => ok.text),
      Effect.mapError((error) => unavailable(error.message)),
    )
    return {
      page: path,
      url: `${DOCS_URL}/${path}`,
      markdown,
    } satisfies DocsPage
  })
