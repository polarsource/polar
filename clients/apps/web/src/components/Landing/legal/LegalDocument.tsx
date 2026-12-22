import type { PropsWithChildren } from 'react'
import { DisplayTitle } from '../DisplayTitle'
import { Ground, PillLink, SPLIT } from '../home/ground'
import { PageHero } from '../home/PageHero'

interface LegalDocumentProps {
  title: string
  /** When the document took effect, as "Label — Date". */
  updated: string
}

/** A legal document: the shared hero, its date beside the text, and the way back to the index. */
export const LegalDocument = ({
  title,
  updated,
  children,
}: PropsWithChildren<LegalDocumentProps>) => {
  const [label, date] = updated.split(' — ')
  return (
    <article className="flex w-full flex-col font-[430] text-[#111112] [&_:is(h2,h3,p,span,li)]:font-[430]!">
      <div className="not-prose">
        <PageHero lead="Legal" title={title} />
      </div>
      <Ground>
        <div className={SPLIT}>
          <div className="not-prose flex flex-col items-start gap-6 self-start lg:sticky lg:top-24 lg:pr-6">
            <DisplayTitle as="h2" size="clamp(1.5rem, 1.9vw, 1.75rem)">
              {label} <span className="block text-[#8a8b8d]">{date}</span>
            </DisplayTitle>
            <PillLink href="/legal" label="All documents" />
          </div>
          <div className="prose-p:text-base! prose-li:text-base! prose-p:mt-0 max-w-3xl min-w-0 [&_table]:text-base [&>:first-child]:mt-0">
            {children}
          </div>
        </div>
      </Ground>
    </article>
  )
}
