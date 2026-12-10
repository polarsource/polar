import { API_VERSION, createClient } from '@polar-sh/client'
import { getPublicServerURL } from '@/utils/api'

export const checkoutClient = createClient(getPublicServerURL(), undefined, {
  'Polar-Version': API_VERSION,
})
