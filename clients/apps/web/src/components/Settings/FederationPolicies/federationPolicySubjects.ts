import {
  FederationPolicyPreset,
  VERCEL_ISSUER_PREFIX,
} from './federationPolicyPresets'

export type RefKind = 'environment' | 'branch'

export interface SubjectParts {
  path: string
  kind: RefKind
  name: string
}

export const buildSubject = ({ path, kind, name }: SubjectParts) => {
  const repository = path.trim()
  const ref = name.trim()
  if (!repository || !ref) return ''
  return kind === 'environment'
    ? `repo:${repository}:environment:${ref}`
    : `repo:${repository}:ref:refs/heads/${ref}`
}

export const parseSubject = (subject: string): SubjectParts | null => {
  if (!subject) return { path: '', kind: 'environment', name: '' }
  const environment = /^repo:([^:]+):environment:(.+)$/.exec(subject)
  if (environment) {
    return { path: environment[1], kind: 'environment', name: environment[2] }
  }
  const branch = /^repo:([^:]+):ref:refs\/heads\/(.+)$/.exec(subject)
  return branch ? { path: branch[1], kind: 'branch', name: branch[2] } : null
}

export interface VercelSubjectParts {
  team: string
  project: string
  environment: string
}

export const getVercelTeam = (issuer: string) =>
  issuer.startsWith(VERCEL_ISSUER_PREFIX)
    ? issuer.slice(VERCEL_ISSUER_PREFIX.length)
    : ''

export const buildVercelSubject = ({
  team,
  project,
  environment,
}: VercelSubjectParts) =>
  project && environment
    ? `owner:${team}:project:${project}:environment:${environment}`
    : ''

export const parseVercelSubject = (
  subject: string,
): VercelSubjectParts | null => {
  const match = /^owner:([^:]*):project:([^:]+):environment:([^:]+)$/.exec(
    subject,
  )
  return match && { team: match[1], project: match[2], environment: match[3] }
}

export const describeSubject = (
  preset: FederationPolicyPreset['value'],
  subject: string,
): { title: string; details: string[] } | null => {
  if (preset === 'github') {
    const parts = parseSubject(subject)
    return (
      parts && {
        title: parts.path.replace(/@\d+/g, ''),
        details: [`${parts.name} ${parts.kind}`],
      }
    )
  }
  if (preset === 'vercel') {
    const parts = parseVercelSubject(subject)
    return (
      parts && {
        title: parts.project,
        details: [parts.team, parts.environment],
      }
    )
  }
  if (preset === 'aws') {
    const match = /^arn:aws[a-z-]*:iam::(\d+):role\/(?:.+\/)?([^/]+)$/.exec(
      subject,
    )
    return match && { title: match[2], details: [`account ${match[1]}`] }
  }
  return null
}
