import type { MarkdownToJSX } from 'markdown-to-jsx/react'
import { lazy, Suspense, useId, useState } from 'react'

const Markdown = lazy(() => import('markdown-to-jsx/react'))

const MARKDOWN_SYNTAX =
  /[\n*_`~#>[\]<|!\\&=]|https?:\/\/|www\.|^\s*(?:[-+]|\d+[.)])\s|^\s*-{3,}\s*$/

export const hasMarkdownSyntax = (content: string) =>
  MARKDOWN_SYNTAX.test(content)

const contents = { display: 'contents' } as const

// If the page re-renders while markdown-to-jsx is still loading, React drops the
// server-rendered markdown and shows the fallback. The fallback renders before
// that markup is removed, so it can keep showing the same HTML instead of the
// raw markdown source.
const ServerRenderedFallback = ({
  id,
  children,
}: {
  id: string
  children: string
}) => {
  const [snapshot] = useState(() => ({
    source: children,
    html:
      typeof document === 'undefined'
        ? undefined
        : document.querySelector(`[data-lazy-markdown="${CSS.escape(id)}"]`)
            ?.innerHTML,
  }))
  const html = snapshot.source === children ? snapshot.html : undefined

  if (!html) {
    return children
  }

  return <span style={contents} dangerouslySetInnerHTML={{ __html: html }} />
}

export const LazyMarkdown = ({
  children,
  options,
}: {
  children: string
  options: MarkdownToJSX.Options
}) => {
  const id = useId()

  if (!hasMarkdownSyntax(children)) {
    return children
  }

  return (
    <span data-lazy-markdown={id} style={contents}>
      <Suspense
        fallback={
          <ServerRenderedFallback id={id}>{children}</ServerRenderedFallback>
        }
      >
        <Markdown options={options}>{children}</Markdown>
      </Suspense>
    </span>
  )
}
