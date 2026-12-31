import { getServerURL } from '@/utils/api'
import { getSSRHeaders } from '@/utils/client'
import { POLAR_OAUTH_LOGIN_HEADER } from '@/utils/login'
import { Metadata } from 'next'
import { cookies, headers } from 'next/headers'
import { redirect } from 'next/navigation'
import AuthorizeErrorPage from './AuthorizeErrorPage'
import AuthorizePage from './AuthorizePage'

export const metadata: Metadata = {
  title: 'Authorize',
}

export default async function Page(props: {
  searchParams: Promise<Record<string, string>>
}) {
  const { polar_request, ...searchParams } = await props.searchParams
  const login = (await headers()).get(POLAR_OAUTH_LOGIN_HEADER)
  const [id, secret] = login?.split('.') ?? []
  if (
    Object.values(searchParams).some(Array.isArray) ||
    (polar_request !== undefined && (!secret || polar_request !== id))
  ) {
    return (
      <AuthorizeErrorPage error="Invalid or expired authorization request." />
    )
  }

  const params = new URLSearchParams(searchParams)
  const requestHeaders = new Headers(getSSRHeaders())
  requestHeaders.set('Cookie', (await cookies()).toString())
  if (secret) {
    requestHeaders.set(
      polar_request ? 'Polar-Login-Resume' : 'Polar-Login-Start',
      secret,
    )
  }
  const response = await fetch(
    `${getServerURL()}/v1/oauth2/authorize?${params}`,
    {
      cache: 'no-store',
      redirect: 'manual',
      headers: requestHeaders,
    },
  )

  if (response.status >= 300 && response.status < 400) {
    redirect(response.headers.get('Location') ?? '/')
  }

  if (response.status === 401) {
    if (!id || polar_request) {
      return <AuthorizeErrorPage error="Please restart authorization." />
    }
    params.set('polar_request', id)
    const locationSearchParam = new URLSearchParams({
      return_to: `/oauth2/authorize?${params}`,
      reauth: '1',
    })

    if (searchParams.do_not_track) {
      locationSearchParam.set('do_not_track', searchParams.do_not_track)
    }
    const location = `/auth?${locationSearchParam.toString()}`
    redirect(location)
  }

  const data = await response.json()

  if (response.status === 400) {
    return (
      <AuthorizeErrorPage
        error={data.error}
        error_description={data.error_description}
        error_uri={data.error_uri}
      />
    )
  }

  const authorizationRequest = response.headers.get('Polar-Consent')
  if (response.ok && authorizationRequest) {
    return (
      <AuthorizePage
        authorizeResponse={data}
        searchParams={searchParams}
        authorizationRequest={authorizationRequest}
      />
    )
  }
  return <AuthorizeErrorPage error="Please restart authorization." />
}
