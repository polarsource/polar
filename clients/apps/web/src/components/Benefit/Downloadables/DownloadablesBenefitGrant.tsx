import { useIsCustomerPortal } from '@/components/CustomerPortal/CustomerPortalProvider'
import { useCustomerDownloadables } from '@/hooks/queries/customerPortal'
import { ArrowDownward, MoreVertOutlined } from '@polar-sh/orbit/icons'
import { Client, schemas, UnauthorizedResponseError } from '@polar-sh/client'
import {
  DEFAULT_LOCALE,
  useTranslations,
  type AcceptedLocale,
} from '@polar-sh/i18n'
import { Alert, Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Pill } from '@polar-sh/orbit'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@polar-sh/ui/components/ui/dropdown-menu'
import { useRouter } from 'next/navigation'
import { type MouseEvent, useCallback, useMemo } from 'react'
import { twMerge } from 'tailwind-merge'
import { FilePreview } from './FileList/FileListItem'

const DOWNLOAD_LINK_EXPIRY_MARGIN_MS = 60_000

const isDownloadLinkExpired = (downloadable: schemas['DownloadableRead']) =>
  new Date(downloadable.file.download.expires_at).getTime() -
    DOWNLOAD_LINK_EXPIRY_MARGIN_MS <=
  Date.now()

const DownloadableItem = ({
  className,
  downloadable,
  historic,
  showActions = true,
  fileIcon,
  onDownload,
}: {
  className?: string
  downloadable: schemas['DownloadableRead']
  historic: boolean
  showActions?: boolean
  fileIcon?: boolean
  onDownload?: (event: MouseEvent<HTMLAnchorElement>) => void
}) => {
  const onCopySHA = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(
        downloadable.file.checksum_sha256_hex ?? '',
      )
    } catch {
      return
    }
  }, [downloadable])

  return (
    <div
      className={twMerge(
        'dark:bg-polar-800 flex w-full flex-row items-center justify-between gap-x-6 rounded-2xl bg-gray-50 px-4 py-3',
        className,
      )}
    >
      <div className="flex w-full min-w-0 shrink flex-row items-center gap-x-4">
        {fileIcon && <FilePreview mimeType={downloadable.file.mime_type} />}
        <div className="flex w-full min-w-0 flex-col gap-y-1">
          <span className="min-w-0 truncate text-sm">
            {downloadable.file.name}
          </span>
          <div className="flex flex-row items-center gap-x-2 text-xs">
            <span className="dark:text-polar-500 text-gray-500">
              {downloadable.file.size_readable}
            </span>
            {historic && (
              <Pill className="text-xxs" color="gray">
                Legacy
              </Pill>
            )}
          </div>
        </div>
      </div>
      <div className="flex flex-row items-center gap-x-2">
        {showActions && (
          <DropdownMenu>
            <DropdownMenuTrigger className="focus:outline-none" asChild>
              <Button
                className={
                  'border-none bg-transparent text-[16px] opacity-50 transition-opacity hover:opacity-100 dark:bg-transparent'
                }
                size="icon"
                variant="secondary"
              >
                <MoreVertOutlined fontSize="inherit" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent
              align="end"
              className="dark:bg-polar-800 bg-gray-50 shadow-lg"
            >
              {downloadable.file.checksum_sha256_hex && (
                <DropdownMenuItem onClick={onCopySHA}>
                  Copy SHA256 Checksum
                </DropdownMenuItem>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        )}
        <a
          className="flex flex-row items-center gap-x-2"
          href={downloadable.file.download.url}
          onClick={onDownload}
          download
        >
          <Button size="icon">
            <ArrowDownward fontSize="inherit" />
          </Button>
        </a>
      </div>
    </div>
  )
}

const DownloadablesBenefitGrant = ({
  api,
  benefitGrant,
  locale = DEFAULT_LOCALE,
}: {
  api: Client
  benefitGrant: schemas['CustomerBenefitGrantDownloadables']
  locale?: AcceptedLocale
}) => {
  const t = useTranslations(locale)
  const router = useRouter()
  const isCustomerPortal = useIsCustomerPortal()
  const {
    benefit: {
      properties: { active_files },
    },
  } = benefitGrant
  const {
    data: downloadables,
    isLoading,
    error,
    refetch,
  } = useCustomerDownloadables(api, {
    benefit_id: benefitGrant.benefit.id,
    limit: 100,
  })
  const sessionExpired = error instanceof UnauthorizedResponseError

  const onDownload = async (
    event: MouseEvent<HTMLAnchorElement>,
    downloadable: schemas['DownloadableRead'],
  ) => {
    if (!isDownloadLinkExpired(downloadable)) {
      return
    }
    event.preventDefault()

    const { data: refreshed, isError } = await refetch()
    if (isError) {
      return
    }
    const refreshedDownloadable = refreshed?.items.find(
      ({ id }) => id === downloadable.id,
    )
    if (refreshedDownloadable) {
      window.location.assign(refreshedDownloadable.file.download.url)
    }
  }

  const activeFileIds = new Set(active_files)

  const sortedDownloadables = useMemo(() => {
    if (!downloadables) return []
    return downloadables.items.sort((a, b) => {
      if (
        active_files.includes(a.file.id) &&
        !active_files.includes(b.file.id)
      ) {
        return -1
      }
      if (
        !active_files.includes(a.file.id) &&
        active_files.includes(b.file.id)
      ) {
        return 1
      }
      return active_files.indexOf(a.file.id) - active_files.indexOf(b.file.id)
    })
  }, [downloadables, active_files])

  if (isLoading) {
    // TODO: Style me
    return <div>Loading...</div>
  }

  return (
    <Box flexDirection="column" rowGap="l" width="100%">
      {sessionExpired && (
        <Alert
          variant="warning"
          title={t('checkout.benefits.downloadables.sessionExpiredTitle')}
          {...(isCustomerPortal && {
            description: t(
              'checkout.benefits.downloadables.sessionExpiredDescription',
            ),
            actions: [
              {
                text: t('checkout.benefits.downloadables.signInAgain'),
                onClick: () => router.refresh(),
              },
            ],
          })}
        />
      )}
      <ul className="flex w-full flex-col gap-y-4">
        {sortedDownloadables.map((downloadable) => (
          <li key={downloadable.id} className="flex w-full flex-col">
            <DownloadableItem
              downloadable={downloadable}
              historic={!activeFileIds.has(downloadable.file.id)}
              onDownload={(event) => onDownload(event, downloadable)}
            />
          </li>
        ))}
      </ul>
    </Box>
  )
}

export default DownloadablesBenefitGrant
