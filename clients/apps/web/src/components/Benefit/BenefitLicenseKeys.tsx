'use client'

import { LicenseKeyModal } from '@/components/Benefit/LicenseKeys/LicenseKeyModal'
import LicenseKeyStatusSelect, {
  LicenseKeyStatusFilter,
  licenseKeyStatusDisplayNames,
} from '@/components/Benefit/LicenseKeys/LicenseKeyStatusSelect'
import { CustomerEntityLink } from '@/components/Customer/CustomerEntityLink'
import { EventTimestamp } from '@/components/Events/EventTimestamp'
import { DATE, SectionTable, STATUS } from '@/components/Shared/SectionTable'
import { CondensedTableEmpty } from '@/components/Shared/CondensedTable'
import { StatusLabel } from '@/components/Shared/StatusIcon'
import { toast } from '@/components/Toast/use-toast'
import {
  useLicenseKey,
  useLicenseKeyRotate,
  useOrganizationLicenseKeys,
} from '@/hooks/queries'
import { useDataTableQueryState } from '@/hooks/useDataTableQueryState'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { InlineModal, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { KeyRound } from '@polar-sh/orbit/icons'
import { parseAsString, parseAsStringLiteral, useQueryStates } from 'nuqs'
import { type ReactNode, useCallback, useState } from 'react'

const STATUS_MARK = {
  granted: { shape: 'check', tone: 'green' },
  disabled: { shape: 'paused', tone: 'yellow' },
  revoked: { shape: 'cross', tone: 'red' },
} as const

const filterParsers = {
  status: parseAsStringLiteral<LicenseKeyStatusFilter>([
    'any',
    'granted',
    'disabled',
    'revoked',
  ]).withDefault('any'),
  license_key_id: parseAsString,
}

export const BenefitLicenseKeys = ({
  organization,
  benefit,
  titleSlot,
}: {
  organization: schemas['Organization']
  benefit: schemas['Benefit']
  titleSlot?: ReactNode
}) => {
  const { pagination, setPagination, resetPage } = useDataTableQueryState()

  const [{ status, license_key_id: deepLinkedLicenseKeyId }, setFilters] =
    useQueryStates(filterParsers)

  const [selectedLicenseKeyId, setSelectedLicenseKeyId] = useState<
    string | null
  >(deepLinkedLicenseKeyId ?? null)
  const [licenseKeyModalView, setLicenseKeyModalView] = useState<
    'details' | null
  >(deepLinkedLicenseKeyId ? 'details' : null)

  const {
    data: licenseKeys,
    isLoading,
    isError,
  } = useOrganizationLicenseKeys({
    organization_id: organization.id,
    benefit_id: benefit.id,
    page: pagination.pageIndex + 1,
    limit: pagination.pageSize,
    ...(status !== 'any' ? { status } : {}),
  })

  const { data: selectedLicenseKey } = useLicenseKey(
    selectedLicenseKeyId ?? undefined,
  )

  const rotateLicenseKey = useLicenseKeyRotate(organization.id)

  const setDeepLinkParam = useCallback(
    (licenseKeyId: string | null) =>
      setFilters({ license_key_id: licenseKeyId }),
    [setFilters],
  )

  const setStatus = (status: LicenseKeyStatusFilter) => {
    setFilters({ status })
    resetPage()
  }

  const closeLicenseKeyModal = useCallback(() => {
    setLicenseKeyModalView(null)
    setSelectedLicenseKeyId(null)
    setDeepLinkParam(null)
  }, [setLicenseKeyModalView, setSelectedLicenseKeyId, setDeepLinkParam])

  const handleRotate = useCallback(async () => {
    if (!selectedLicenseKeyId || rotateLicenseKey.isPending) {
      return
    }

    const { error } = await rotateLicenseKey.mutateAsync(selectedLicenseKeyId)
    if (error) {
      toast({
        title: 'License Key Rotation Failed',
        description: extractApiErrorMessage(error),
      })
      return
    }

    toast({
      title: 'License Key Rotated',
      description:
        'The previous key no longer validates. Copy the new key and share it with your customer.',
    })
  }, [rotateLicenseKey, selectedLicenseKeyId])

  const rows = licenseKeys?.items ?? []

  return (
    <>
      <SectionTable
        title="License keys"
        titleSlot={titleSlot}
        aside={
          <Box width="auto">
            <LicenseKeyStatusSelect
              statuses={['granted', 'disabled', 'revoked']}
              value={status}
              onChange={setStatus}
            />
          </Box>
        }
        rows={rows}
        getRowId={(licenseKey) => licenseKey.id}
        isLoading={isLoading}
        selectedId={selectedLicenseKeyId}
        onSelect={(id) => {
          if (rotateLicenseKey.isPending) {
            return
          }
          setSelectedLicenseKeyId(id)
          setDeepLinkParam(id)
          setLicenseKeyModalView('details')
        }}
        pagination={{
          page: pagination.pageIndex + 1,
          totalPages: licenseKeys?.pagination.max_page ?? 1,
          onPageChange: (page) =>
            setPagination({ ...pagination, pageIndex: page - 1 }),
        }}
        empty={
          isError ? (
            <CondensedTableEmpty
              icon={KeyRound}
              title="License keys failed to load"
            />
          ) : status === 'any' ? (
            <CondensedTableEmpty
              icon={KeyRound}
              title="No license keys yet"
              description="Keys show up once a customer gets this benefit."
            />
          ) : (
            <CondensedTableEmpty
              icon={KeyRound}
              title="No license keys match"
            />
          )
        }
        columns={[
          {
            id: 'customer',
            header: 'Customer',
            meta: { grow: 1, minWidth: 140, skeleton: [140, 110, 160] },
            cell: ({ row }) => (
              <CustomerEntityLink
                organization={organization}
                customer={row.original.customer}
              />
            ),
          },
          {
            id: 'key',
            header: 'License key',
            meta: { grow: 1, minWidth: 140, skeleton: [150, 150] },
            cell: ({ row }) => (
              <Text monospace truncate>
                {row.original.display_key}
              </Text>
            ),
          },
          {
            id: 'status',
            header: 'Status',
            meta: { ...STATUS, skeleton: [64, 72] },
            cell: ({ row: { original: licenseKey } }) => (
              <StatusLabel
                {...STATUS_MARK[licenseKey.status]}
                label={licenseKeyStatusDisplayNames[licenseKey.status]}
              />
            ),
          },
          {
            id: 'date',
            header: 'Created',
            meta: { ...DATE, skeleton: [88] },
            cell: ({ row }) => (
              <EventTimestamp
                timestamp={row.original.created_at}
                focusable={false}
              />
            ),
          },
        ]}
      />
      <InlineModal
        modalContent={
          selectedLicenseKey ? (
            <LicenseKeyModal
              organization={organization}
              licenseKey={selectedLicenseKey}
              onClose={closeLicenseKeyModal}
              onRotate={handleRotate}
            />
          ) : null
        }
        isShown={licenseKeyModalView === 'details'}
        hide={closeLicenseKeyModal}
      />
    </>
  )
}
