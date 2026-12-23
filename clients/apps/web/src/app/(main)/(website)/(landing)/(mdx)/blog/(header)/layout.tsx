import { ArticleLayout } from '@/components/Layout/Public/ArticleLayout'

export const dynamic = 'force-static'
export const dynamicParams = false

export default function BlogLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <ArticleLayout className="prose-p:mt-0 prose-p:mb-4 prose-p:text-base! prose-li:text-base! prose-h3:mt-10 prose-h3:mb-3 prose-h4:mt-4 prose-pre:my-6 prose-ol:my-4 prose-ul:my-4 prose-table:my-6 prose-blockquote:mt-0! prose-blockquote:mb-6! [&_h3+h4]:mt-0 [&_img]:my-10 [&_table]:text-base">
      {children}
    </ArticleLayout>
  )
}
