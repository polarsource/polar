import { ArrowOutwardOutlined } from '@polar-sh/orbit/icons'
import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { PropsWithChildren } from 'react'
import { PolarLogotype } from '../Layout/Public/PolarLogotype'
import { CookiePreferencesButton } from '../Privacy/CookiePreferencesButton'

const Footer = () => {
  return (
    <Box
      as="footer"
      width="100%"
      maxWidth="80rem"
      flexDirection="column"
      marginTop={{ base: 'none', md: '2xl' }}
      paddingHorizontal={{ base: 'xl', md: 'none' }}
      paddingVertical={{ base: '4xl', md: '5xl' }}
      borderTopWidth={1}
      borderStyle="solid"
      borderColor="border-primary"
    >
      <Grid
        width="100%"
        templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
        gap={{ base: '3xl', lg: 'l' }}
      >
        <Box
          flexDirection="column"
          justifyContent="between"
          alignItems="start"
          rowGap="3xl"
        >
          <PolarLogotype
            className="ml-2 md:ml-0"
            logoVariant="logotype"
            size={133}
          />
          <Box flexDirection="column" rowGap="xl">
            <Link
              href="/signup"
              className="w-fit border-b border-current pb-0.5"
            >
              <Box
                as="span"
                display="inline-flex"
                alignItems="center"
                columnGap="s"
                color="text-primary"
              >
                <Text as="span" fontSize={3} textWrap="pretty" color="inherit">
                  Get Started
                </Text>
                <ArrowOutwardOutlined fontSize="inherit" />
              </Box>
            </Link>
            <Text fontSize={3} textWrap="pretty" color="text-secondary">
              &copy; Polar Software, Inc. {new Date().getFullYear()}
            </Text>
          </Box>
        </Box>

        <Grid
          templateColumns={{ base: '1fr', sm: 'repeat(2, 1fr)' }}
          columnGap="l"
          rowGap="3xl"
        >
          <FooterSection title="Features">
            <FooterLink href="/features/usage-billing">
              Usage Billing
            </FooterLink>
            <FooterLink href="/features/subscriptions">
              Subscriptions
            </FooterLink>
            <FooterLink href="/features/seats">Seats</FooterLink>
            <FooterLink href="/features/credits">Credits</FooterLink>
            <FooterLink href="/features/trials">Trials</FooterLink>
            <FooterLink href="/features/discounts">Discounts</FooterLink>
            <FooterLink href="/features/cost-insights">
              Cost Insights
            </FooterLink>
            <FooterLink href="/features/finance">Finance</FooterLink>
            <FooterLink href="/features/versioning">Versioning</FooterLink>
            <FooterLink href="/features/merchant-of-record">
              Merchant of Record
            </FooterLink>
          </FooterSection>

          <FooterSection title="Resources">
            <FooterLink href="/integrate">Integrate</FooterLink>
            <FooterLink href="/resources/why">Why Polar</FooterLink>
            <FooterLink href="/resources/merchant-of-record">
              Merchant of Record
            </FooterLink>
            <FooterLink href="/resources/pricing">Pricing</FooterLink>
            <FooterLink href="/downloads">Downloads</FooterLink>
          </FooterSection>

          <FooterSection title="Company">
            <FooterLink href="/company">About Polar</FooterLink>
            <FooterLink href="https://github.com/polarsource">
              GitHub
            </FooterLink>
            <FooterLink href="https://x.com/polar_sh">X / Twitter</FooterLink>
            <FooterLink href="https://polar.sh/assets/brand/polar_brand.zip">
              Brand Assets
            </FooterLink>
            <FooterLink href="https://polar.sh/legal">Legal</FooterLink>
            <CookiePreferencesButton />
          </FooterSection>

          <FooterSection title="Support">
            <FooterLink href="https://polar.sh/docs">Docs</FooterLink>
            <FooterLink href="mailto:support@polar.sh">Contact</FooterLink>
            <FooterLink href="https://status.polar.sh">
              Service Status
            </FooterLink>
          </FooterSection>
        </Grid>
      </Grid>
    </Box>
  )
}

export default Footer

const FooterSection = ({
  title,
  children,
}: PropsWithChildren<{ title: string }>) => (
  <Box flexDirection="column" rowGap="m">
    <Text as="h3" fontSize={3} textWrap="pretty" color="text-secondary">
      {title}
    </Text>
    <Box flexDirection="column" rowGap="xs">
      {children}
    </Box>
  </Box>
)

const FooterLink = ({
  href,
  children,
}: PropsWithChildren<{ href: string }>) => (
  <Link href={href}>
    <Box
      as="span"
      display="inline-flex"
      alignItems="center"
      columnGap="xs"
      color={{ base: 'text-primary', hover: 'text-secondary' }}
      transitionProperty="colors"
      transitionDuration="fast"
    >
      <Text as="span" fontSize={3} textWrap="pretty" color="inherit">
        {children}
      </Text>
    </Box>
  </Link>
)
