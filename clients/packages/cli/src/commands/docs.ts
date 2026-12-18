import { Effect } from 'effect'
import { Argument, Command } from 'effect/cli'
import { DocsPage, DocsSearch } from '@/schemas/Docs'
import { readDocsPage, searchDocs } from '@/services/docs'
import { output } from '@/utils/command'

const search = Command.make('search', {
  query: Argument.String('query').pipe(
    Argument.withDescription(
      'What to look for, in natural language or keywords. Quotes are optional',
    ),
    Argument.atLeast(1),
  ),
}).pipe(
  Command.withDescription(
    'Search the Polar docs for guides, concepts and integration examples. Prints the matching sections as markdown, with the page to read in full',
  ),
  Command.withExamples([
    {
      command: 'polar docs search usage based billing with meters',
      description: 'Find the sections that explain usage-based billing',
    },
    {
      command: 'polar docs search "verify webhook signatures" --json',
      description: 'Get the results as JSON',
    },
  ]),
  output({
    result: DocsSearch,
    run: ({ query }) =>
      Effect.gen(function* () {
        const joined = query.join(' ')
        return { query: joined, results: yield* searchDocs(joined) }
      }),
    render: ({ query, results }: DocsSearch) =>
      results.length === 0
        ? [`No results for "${query}"`]
        : [
            results
              .map(
                ({ title, page, url, content }) =>
                  `Page: ${page}\nURL: ${url}\n\n${content.startsWith('#') ? '' : `## ${title}\n\n`}${content}`,
              )
              .join('\n\n---\n\n'),
            '',
            'Read a whole page with `polar docs read <page>`',
          ],
  }),
)

const read = Command.make('read', {
  page: Argument.String('page').pipe(
    Argument.withDescription(
      'Page path or URL from `polar docs search`, e.g. features/checkout/links',
    ),
  ),
}).pipe(
  Command.withDescription('Print a whole Polar docs page as markdown'),
  Command.withExamples([
    {
      command: 'polar docs read features/checkout/links',
      description: 'Read the checkout links page',
    },
    {
      command: 'polar docs read https://polar.sh/docs/concepts/usage --json',
      description: 'Read a page by URL and get it as JSON',
    },
  ]),
  output({
    result: DocsPage,
    run: ({ page }) => readDocsPage(page),
    render: ({ markdown }: DocsPage) => [markdown],
  }),
)

export const docs = Command.make('docs').pipe(
  Command.withDescription(
    'Search and read the Polar documentation from the terminal',
  ),
  Command.withSubcommands([search, read]),
)
