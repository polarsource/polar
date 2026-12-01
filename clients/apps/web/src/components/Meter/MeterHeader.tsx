'use client'

import { CatalogVersionLabel } from '@/components/Products/CatalogVersionLabel'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { useToast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { useHasPermission } from '@/hooks/permissions'
import { useUpdateMeter } from '@/hooks/queries/meters'
import { apiErrorToast } from '@/utils/api/errors'
import { permissionDeniedMessage } from '@/utils/permissions'
import { schemas } from '@polar-sh/client'
import { Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Archive, Copy, Pencil, RotateCcw } from '@polar-sh/orbit/icons'
import { useRouter, useSearchParams } from 'next/navigation'
import { MeterSentence } from './MeterSentence'
import { MeterVersionSelect } from './MeterVersionSelect'

export const MeterHeader = ({
  organization,
  meter,
}: {
  organization: schemas['Organization']
  meter: schemas['Meter']
}) => {
  const router = useRouter()
  const searchParams = useSearchParams()
  const { toast } = useToast()
  const safeCopy = useSafeCopy(toast)
  const updateMeter = useUpdateMeter(meter.id)
  const canManage = useHasPermission(organization.id, 'products:manage')
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false
  const metersPath = `/dashboard/${organization.slug}/products/meters`

  const toggleArchived = async () => {
    if (!canManage) {
      toast({
        title: 'Restricted access',
        description: permissionDeniedMessage('products:manage'),
      })
      return
    }
    const archiving = !meter.archived_at
    const { error } = await updateMeter.mutateAsync({ is_archived: archiving })
    if (error) {
      apiErrorToast(error, toast)
      return
    }
    toast({ title: archiving ? 'Meter archived' : 'Meter restored' })
    const filter = searchParams.get('filter') ?? 'active'
    if (archiving && filter === 'active') {
      // Gone from the list it was picked from, so move on to the next one.
      router.push(`${metersPath}?${searchParams.toString()}`)
    } else if (!archiving && filter === 'archived') {
      const params = new URLSearchParams(searchParams.toString())
      params.set('filter', 'active')
      router.push(`${metersPath}/${meter.id}?${params.toString()}`)
    } else {
      router.refresh()
    }
  }

  const editActions =
    !managedAsCode && canManage
      ? [
          {
            key: 'edit',
            label: 'Edit meter',
            icon: <Pencil />,
            onSelect: () => router.push(`${metersPath}/${meter.id}/edit`),
          },
        ]
      : []
  const copyActions = [
    {
      key: 'copy-id',
      label: 'Copy meter ID',
      icon: <Copy />,
      onSelect: () =>
        safeCopy(meter.id).then(() => toast({ title: 'Meter ID copied' })),
    },
    ...(meter.external_id
      ? [
          {
            key: 'copy-external-id',
            label: 'Copy external ID',
            icon: <Copy />,
            onSelect: () =>
              safeCopy(meter.external_id ?? '').then(() =>
                toast({ title: 'External ID copied' }),
              ),
          },
        ]
      : []),
  ]
  const manageActions = managedAsCode
    ? []
    : [
        {
          key: 'archive',
          label: meter.archived_at ? 'Restore meter' : 'Archive meter',
          icon: meter.archived_at ? <RotateCcw /> : <Archive />,
          onSelect: toggleArchived,
        },
      ]

  return (
    <Box
      alignItems="start"
      justifyContent="between"
      gap="l"
      paddingTop="2xl"
      paddingBottom="xl"
    >
      <Box flexDirection="column" rowGap="s" minWidth={0}>
        <Box alignItems="center" gap="m" minWidth={0} flexWrap="wrap">
          <Text variant="heading-xxs" as="h1" truncate>
            {meter.name}
          </Text>
          <CatalogVersionLabel organization={organization} version={meter} />
          {meter.archived_at && (
            <Text variant="caption" color="muted">
              Archived
            </Text>
          )}
        </Box>
        <MeterSentence meter={meter} />
      </Box>
      <Box alignItems="center" gap="xs" flexShrink={0}>
        <MeterVersionSelect organization={organization} meter={meter} />
        <ToolbarActionsMenu
          groups={[editActions, copyActions, manageActions]}
        />
      </Box>
    </Box>
  )
}
