import { Data, Schema } from 'effect'

export class DocsError extends Data.TaggedError('DocsError')<{
  message: string
  hint?: string
}> {}

export const DocsSearchResult = Schema.Struct({
  title: Schema.String,
  page: Schema.String,
  url: Schema.String,
  content: Schema.String,
})
export type DocsSearchResult = typeof DocsSearchResult.Type

export const DocsSearch = Schema.Struct({
  query: Schema.String,
  results: Schema.Array(DocsSearchResult),
})
export type DocsSearch = typeof DocsSearch.Type

export const DocsPage = Schema.Struct({
  page: Schema.String,
  url: Schema.String,
  markdown: Schema.String,
})
export type DocsPage = typeof DocsPage.Type
