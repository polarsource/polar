import type { ReactNode } from 'react'

export type SealKind = 'soc' | 'iso' | 'pci' | 'gdpr'

const STARS = Array.from({ length: 12 }, (_, index) => index * 30)

const Label = ({
  children,
  size = 13,
}: {
  children: string
  size?: number
}) => (
  <text
    x={48}
    y={48}
    textAnchor="middle"
    dominantBaseline="central"
    fontSize={size}
    fill="currentColor"
    stroke="none"
  >
    {children}
  </text>
)

const DRAWINGS: Record<SealKind, ReactNode> = {
  soc: (
    <>
      <path d="M22 38A28 28 0 0 1 74 38" />
      <path d="M22 58A28 28 0 0 0 74 58" />
      <Label>SOC 2</Label>
    </>
  ),
  iso: (
    <>
      <path d="M32 38C34 22 40 8 48 4C56 8 62 22 64 38" />
      <path d="M32 58C34 74 40 88 48 92C56 88 62 74 64 58" />
      <path d="M16 18C34 28 62 28 80 18" />
      <path d="M16 78C34 68 62 68 80 78" />
      <Label size={11.5}>ISO 27001</Label>
    </>
  ),
  pci: (
    <>
      <path d="M48 4V30M48 66V92" />
      <rect x={20} y={30} width={56} height={36} rx={5} />
      <Label size={11.5}>PCI DSS</Label>
    </>
  ),
  gdpr: (
    <>
      {STARS.map((angle) => (
        <path
          key={angle}
          d="M48 3L49.4 6.9L53.5 7L50.2 9.5L51.4 13.5L48 11.1L44.6 13.5L45.8 9.5L42.5 7L46.6 6.9Z"
          transform={`rotate(${angle} 48 48) rotate(${-angle} 48 8.5)`}
          fill="currentColor"
          stroke="none"
        />
      ))}
      <Label>GDPR</Label>
    </>
  ),
}

/** A line-drawn seal. The outer ring stays dashed while an audit is still open. */
export const Seal = ({
  kind,
  open = false,
}: {
  kind: SealKind
  open?: boolean
}) => (
  <svg
    viewBox="3 3 90 90"
    width={64}
    height={64}
    fill="none"
    stroke="currentColor"
    strokeWidth={1.25}
    aria-hidden
  >
    {kind === 'gdpr' ? null : (
      <circle
        cx={48}
        cy={48}
        r={44}
        strokeDasharray={open ? '3 4' : undefined}
      />
    )}
    {DRAWINGS[kind]}
  </svg>
)
