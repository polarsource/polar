export type EligibilityVerdict = 'supported' | 'review' | 'unsupported'

export interface EligibilityCategory {
  value: string
  label: string
  verdict: EligibilityVerdict
  note?: string
}

export const ELIGIBILITY_CATEGORIES: EligibilityCategory[] = [
  {
    value: 'saas',
    label: 'Software or SaaS',
    verdict: 'supported',
  },
  {
    value: 'ai-product',
    label: 'AI product, agent or API',
    verdict: 'supported',
    note: 'Tools that mainly generate text, images, video, voice or music get a closer review.',
  },
  {
    value: 'digital-assets',
    label: 'Templates, code, fonts, icons or design assets',
    verdict: 'supported',
  },
  {
    value: 'premium-access',
    label: 'Courses, private repositories or premium content',
    verdict: 'supported',
  },
  {
    value: 'games',
    label: 'Games',
    verdict: 'supported',
    note: 'Loot boxes, mystery boxes and cheats are not supported.',
  },
  {
    value: 'ebooks',
    label: 'eBooks',
    verdict: 'review',
  },
  {
    value: 'ai-generation',
    label: 'AI content generation (text, image, video, voice)',
    verdict: 'review',
    note: 'Face swaps, deepfakes, voice cloning and adult content are not supported.',
  },
  {
    value: 'marketing-tools',
    label: 'Marketing, outreach or directory tools',
    verdict: 'review',
    note: 'Lead generation, bulk SMS and fake reviews are not supported.',
  },
  {
    value: 'hosting',
    label: 'VPN, VPS or hosting',
    verdict: 'review',
  },
  {
    value: 'pre-orders',
    label: 'Pre-orders or paid waitlists',
    verdict: 'review',
  },
  {
    value: 'services',
    label: 'Consulting, coaching, agency or freelance work',
    verdict: 'unsupported',
  },
  {
    value: 'physical',
    label: 'Physical products',
    verdict: 'unsupported',
  },
  {
    value: 'marketplace',
    label: 'A marketplace selling other people’s products',
    verdict: 'unsupported',
  },
  {
    value: 'donations',
    label: 'Donations, sponsorships or crowdfunding',
    verdict: 'unsupported',
  },
  {
    value: 'financial',
    label: 'Trading, investing, financial advice or crypto',
    verdict: 'unsupported',
  },
  {
    value: 'adult-gambling',
    label: 'Adult content, gambling or betting',
    verdict: 'unsupported',
  },
  {
    value: 'health',
    label: 'Medical or health advice',
    verdict: 'unsupported',
  },
  {
    value: 'other',
    label: 'Something else',
    verdict: 'review',
  },
]

export const VERDICT_COPY: Record<
  EligibilityVerdict,
  { title: string; description: string }
> = {
  supported: {
    title: 'Very likely a fit',
    description:
      'Create an organization and submit it for review. The automated review usually takes a couple of minutes and gives you a definite answer.',
  },
  review: {
    title: 'Possibly, after a closer review',
    description:
      'Approval depends on the product, its safeguards and the business behind it. Submit your organization for review and we’ll ask if we need more information.',
  },
  unsupported: {
    title: 'Not supported on Polar',
    description:
      'Polar is built for software and digital products, so we can’t accept this category. The Acceptable Use Policy explains why.',
  },
}
