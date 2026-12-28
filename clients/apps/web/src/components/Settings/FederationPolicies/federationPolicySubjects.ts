import { schemas } from '@polar-sh/client'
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
  if (!repository || repository.includes(':') || !ref) return ''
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

interface VercelSubjectParts {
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
}: VercelSubjectParts) => {
  const parts = [project.trim(), environment.trim()]
  if (parts.some((part) => !part || part.includes(':'))) return ''
  return `owner:${team}:project:${parts[0]}:environment:${parts[1]}`
}

export const parseVercelSubject = (
  subject: string,
): VercelSubjectParts | null => {
  const match = /^owner:([^:]*):project:([^:]+):environment:([^:]+)$/.exec(
    subject,
  )
  return match && { team: match[1], project: match[2], environment: match[3] }
}

export const describePolicy = (
  preset: FederationPolicyPreset,
  { issuer, subject }: Pick<schemas['FederationPolicy'], 'issuer' | 'subject'>,
  members?: schemas['OrganizationMember'][],
): { title: string; details: string[] } => {
  const { label } = preset
  switch (preset.value) {
    case 'github': {
      const pullRequest = /^repo:([^:]+):pull_request$/.exec(subject)
      const parts = parseSubject(subject)
      const path = pullRequest?.[1] ?? parts?.path
      if (!path) break
      return {
        title: path.replace(/@\d+/g, ''),
        details: [
          label,
          parts
            ? `${parts.kind === 'environment' ? 'Environment' : 'Branch'} ${parts.name}`
            : 'Pull requests',
        ],
      }
    }
    case 'vercel': {
      const parts = parseVercelSubject(subject)
      if (!parts) break
      return {
        title: `${parts.team}/${parts.project}`,
        details: [label, `Environment ${parts.environment}`],
      }
    }
    case 'aws': {
      const match = /^arn:aws[a-z-]*:iam::(\d+):role\/(?:.+\/)?([^/]+)$/.exec(
        subject,
      )
      if (!match) break
      return { title: match[2], details: [label, `Account ${match[1]}`] }
    }
    case 'google':
      return { title: `Service account ${subject}`, details: [label] }
    case 'cli': {
      const member = members?.find(({ user_id }) => user_id === subject)
      if (member) return { title: member.email, details: [label] }
      return {
        title: `User ${subject}`,
        details: members ? [label, 'Not in this organization'] : [label],
      }
    }
    case 'custom': {
      const host = issuer.replace(/^https?:\/\//, '')
      const account = /^system:serviceaccount:([^:]+):([^:]+)$/.exec(subject)
      return account
        ? {
            title: `${account[1]}/${account[2]}`,
            details: ['Kubernetes', host],
          }
        : { title: subject, details: [host] }
    }
  }
  return { title: subject, details: [label] }
}
