import { TranslationsProvider } from '@/components/i18n/TranslationsProvider'
import { getServerSideAPI } from '@/utils/client/serverside'
import { getBrowserLocale } from '@/utils/i18n'
import { schemas } from '@polar-sh/client'
import {
  type AcceptedLocale,
  DEFAULT_LOCALE,
  isAcceptedLocale,
  loadTranslations,
} from '@polar-sh/i18n'
import { headers } from 'next/headers'
import { Navigation } from './Navigation'
import { PortalShell } from './PortalShell'

async function getCustomerLocale(token: string): Promise<string | null> {
  const api = await getServerSideAPI(token)
  const { data: customer } = await api.GET('/v1/customer-portal/customers/me')
  return customer?.locale ?? null
}

export async function CustomerPortalPage({
  organization,
  searchParams,
  children,
}: {
  organization: schemas['CustomerOrganization']
  searchParams: {
    customer_session_token?: string
    member_session_token?: string
    locale?: string
  }
  children: React.ReactNode
}) {
  const token =
    searchParams.customer_session_token ?? searchParams.member_session_token

  const localizationEnabled =
    organization.organization_features?.checkout_localization_enabled ?? false

  let locale: AcceptedLocale = DEFAULT_LOCALE

  if (localizationEnabled) {
    const localeParam = searchParams.locale
    const overrideLocale =
      localeParam && isAcceptedLocale(localeParam) ? localeParam : null

    const customerLocale =
      !overrideLocale && token ? await getCustomerLocale(token) : null

    const browserLocale = getBrowserLocale(
      (await headers()).get('accept-language'),
    )

    if (overrideLocale) {
      locale = overrideLocale
    } else if (customerLocale && isAcceptedLocale(customerLocale)) {
      locale = customerLocale
    } else if (browserLocale) {
      locale = browserLocale
    }
  }

  const messages = await loadTranslations(locale)

  return (
    <TranslationsProvider locale={locale} messages={messages}>
      <PortalShell
        organization={organization}
        sidebar={
          <Navigation
            organization={organization}
            locale={locale}
            localizationEnabled={localizationEnabled}
          />
        }
      >
        {children}
      </PortalShell>
    </TranslationsProvider>
  )
}
