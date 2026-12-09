export const POLAR_EMBED_ORIGIN_HEADER = 'x-polar-embed-origin'

export const isDarkEmbedRequestPath = (requestPath: string | null): boolean => {
  const searchParams = new URLSearchParams(requestPath?.split('?')[1])
  return (
    searchParams.get('embed') === 'true' && searchParams.get('theme') === 'dark'
  )
}
