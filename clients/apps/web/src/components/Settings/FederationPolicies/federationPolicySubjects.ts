import { FederationPolicyPreset } from './federationPolicyPresets'
import { parseSubject } from './FederationPolicySubjectInput'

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
    const match = /^owner:([^:]+):project:([^:]+):environment:([^:]+)$/.exec(
      subject,
    )
    return match && { title: match[2], details: [match[1], match[3]] }
  }
  if (preset === 'aws') {
    const match = /^arn:aws[a-z-]*:iam::(\d+):role\/(?:.+\/)?([^/]+)$/.exec(
      subject,
    )
    return match && { title: match[2], details: [`account ${match[1]}`] }
  }
  return null
}
