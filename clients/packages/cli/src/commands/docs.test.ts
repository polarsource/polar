import { expect, test } from 'vitest'
import { Effect, Exit, Option } from 'effect'
import { docs } from '@/commands/docs'
import { DocsError } from '@/schemas/Docs'
import { DOCS_MCP_URL } from '@/services/docs'
import { runCli } from '@/utils/test-utils/cli'
import { fakeHttp } from '@/utils/test-utils/http'

const sse = (payload: unknown) =>
  new Response(`event: message\ndata: ${JSON.stringify(payload)}\n\n`, {
    headers: { 'content-type': 'text/event-stream' },
  })

const searchResponse = sse({
  jsonrpc: '2.0',
  id: 1,
  result: {
    content: [
      {
        type: 'text',
        text: 'Title: Checkout Links\nLink: https://polar.sh/docs/features/checkout/links\nPage: features/checkout/links\nContent: Share a link that opens a checkout.\n\nNo code needed.',
      },
    ],
  },
})

const run = async (args: string[], http: ReturnType<typeof fakeHttp>) => {
  const cli = runCli(docs, args)
  const exit = await Effect.runPromiseExit(
    cli.effect.pipe(Effect.provide(http.layer)),
  )
  return { cli, exit }
}

test('search joins the words into one query and returns structured results', async () => {
  const http = fakeHttp({ [`POST ${DOCS_MCP_URL}`]: searchResponse })
  const { cli } = await run(['search', 'checkout', 'links', '--json'], http)

  expect(await http.requests[0]?.json()).toMatchObject({
    method: 'tools/call',
    params: { name: 'search_polar', arguments: { query: 'checkout links' } },
  })
  expect(JSON.parse(cli.output())).toEqual({
    query: 'checkout links',
    results: [
      {
        title: 'Checkout Links',
        page: 'features/checkout/links',
        url: 'https://polar.sh/docs/features/checkout/links',
        content: 'Share a link that opens a checkout.\n\nNo code needed.',
      },
    ],
  })
})

test('search prints markdown with the page to read', async () => {
  const http = fakeHttp({ [`POST ${DOCS_MCP_URL}`]: searchResponse })
  const { cli } = await run(['search', 'checkout links'], http)

  expect(cli.output()).toContain(
    'Page: features/checkout/links\nURL: https://polar.sh/docs/features/checkout/links\n\n## Checkout Links\n\nShare a link',
  )
})

test('search fails with a DocsError when the search tool errors', async () => {
  const http = fakeHttp({
    [`POST ${DOCS_MCP_URL}`]: () =>
      Response.json({
        jsonrpc: '2.0',
        id: 1,
        result: { content: [{ type: 'text', text: 'boom' }], isError: true },
      }),
  })
  const { exit } = await run(['search', 'anything'], http)

  expect(Exit.findErrorOption(exit)).toEqual(
    Option.some(
      new DocsError({
        message: 'Could not reach the Polar docs: boom',
        hint: 'Browse them at https://polar.sh/docs',
      }),
    ),
  )
})

test('read normalizes a docs URL and returns the page markdown', async () => {
  const http = fakeHttp({
    'https://polar.sh/docs/features/checkout/links.md': new Response(
      '# Checkout Links',
    ),
  })
  const { cli } = await run(
    ['read', 'https://polar.sh/docs/features/checkout/links#create', '--json'],
    http,
  )

  expect(JSON.parse(cli.output())).toEqual({
    page: 'features/checkout/links',
    url: 'https://polar.sh/docs/features/checkout/links',
    markdown: '# Checkout Links',
  })
})

test('read reports a missing page', async () => {
  const http = fakeHttp({
    'https://polar.sh/docs/nope.md': new Response('', { status: 404 }),
  })
  const { exit } = await run(['read', 'nope'], http)

  expect(Exit.findErrorOption(exit)).toEqual(
    Option.some(
      new DocsError({
        message: 'No Polar docs page at nope',
        hint: 'Find the page with `polar docs search <query>`',
      }),
    ),
  )
})

test('read refuses pages outside the docs', async () => {
  const http = fakeHttp()
  const { exit } = await run(['read', 'https://example.com/docs/x'], http)

  expect(http.requests).toHaveLength(0)
  expect(Exit.isFailure(exit)).toBe(true)
})

test('read reports a malformed URL as a DocsError', async () => {
  const http = fakeHttp()
  const { exit } = await run(['read', 'https://exa mple.com'], http)

  expect(http.requests).toHaveLength(0)
  expect(Exit.findErrorOption(exit)).toEqual(
    Option.some(
      new DocsError({
        message: 'Not a Polar docs page: https://exa mple.com',
        hint: 'Pass a page from `polar docs search`, e.g. features/checkout/links',
      }),
    ),
  )
})
