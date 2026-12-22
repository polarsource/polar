export const dynamic = 'force-static'
export const dynamicParams = false

export default function LegalLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return <div className="w-full">{children}</div>
}
