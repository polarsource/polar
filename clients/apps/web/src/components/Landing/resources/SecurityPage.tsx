import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { FeatureChapter, SectionTitle } from '../features/FeatureChapter'
import { FeaturePageLayout, FeatureSplit } from '../features/FeaturePageLayout'
import { AuditBoard } from '../security/AuditBoard'
import { InspectLinks } from '../security/InspectLinks'
import { SecurityHero } from '../security/SecurityHero'

const CONTACT = 'mailto:support@polar.sh'

export const SecurityPage = () => (
  <FeaturePageLayout>
    <SecurityHero />

    <FeatureChapter
      divider={false}
      aside={<SectionTitle>Compliance</SectionTitle>}
    >
      <AuditBoard />
    </FeatureChapter>

    <FeatureSplit
      title="Sign-in you control"
      description="Your identity provider decides who gets in."
      bullets={[
        {
          title: 'Single Sign-On',
          description:
            'Google Workspace, Okta, Microsoft Entra ID or any OpenID Connect provider. Included in the Scale plan.',
        },
        {
          title: 'Two-factor authentication',
          description: 'Any account can add a second factor to its sign-in.',
        },
        {
          title: 'Verified domains',
          description:
            'Prove you own your email domain over DNS before any account on it is managed by your company.',
        },
      ]}
    />

    <FeatureChapter aside={<SectionTitle>Open to inspection</SectionTitle>}>
      <InspectLinks />
    </FeatureChapter>

    <Box
      as="section"
      width="100%"
      flexDirection="column"
      alignItems="center"
      rowGap="3xl"
      paddingVertical={{ base: '4xl', md: '5xl' }}
      borderTopWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      <Box flexDirection="column" alignItems="center" textAlign="center">
        <Text variant="heading-xs" as="h2" wrap="balance">
          Running a vendor review
        </Text>
        <Text variant="heading-xs" as="p" color="muted" wrap="balance">
          Send us your questionnaire and we will answer it.
        </Text>
      </Box>
      <Button asChild size="lg">
        <a href={CONTACT}>Contact us</a>
      </Button>
    </Box>
  </FeaturePageLayout>
)
