import { ManagedAsCodeHint } from '@/components/Dashboard/ManagedAsCodeBadge'
import { ConfirmModal } from '@/components/Modal/ConfirmModal'
import { useModal } from '@/components/Modal/useModal'
import { CondensedTableEmpty } from '@/components/Shared/CondensedTable'
import { LIMIT, SectionTable } from '@/components/Shared/SectionTable'
import { SkeletonBar } from '@/components/Shared/SkeletonBar'
import { ToolbarActionsMenu } from '@/components/Shared/Toolbar/ToolbarActionsMenu'
import { useToast } from '@/components/Toast/use-toast'
import { useSafeCopy } from '@/hooks/clipboard'
import { useCustomFields, useDeleteCustomField } from '@/hooks/queries'
import { useProducts } from '@/hooks/queries/products'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { schemas } from '@polar-sh/client'
import { InlineModal, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Copy,
  Lock,
  Pencil,
  TextCursorInput,
  Trash2,
} from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { type ReactNode, useState } from 'react'
import CustomFieldTypeLabel from './CustomFieldTypeLabel'
import UpdateCustomFieldModalContent from './UpdateCustomFieldModalContent'

type CustomField = schemas['CustomField']

const PRODUCTS_NAMED = 2

const Products = ({
  names,
  isError,
}: {
  names: string[] | undefined
  isError: boolean
}) => {
  if (isError) return <Text color="muted">Failed to load</Text>
  if (!names) return <SkeletonBar width={120} height={14} />
  if (names.length === 0) return <Text color="muted">None</Text>
  const more = names.length - PRODUCTS_NAMED
  return (
    <Text truncate>
      {names.slice(0, PRODUCTS_NAMED).join(', ')}
      {more > 0 && ` +${more}`}
    </Text>
  )
}

export const CustomFieldsTable = ({
  organization,
  titleSlot,
}: {
  organization: schemas['Organization']
  titleSlot: ReactNode
}) => {
  const { toast } = useToast()
  const safeCopy = useSafeCopy(toast)
  const managedAsCode =
    organization.feature_settings?.config_as_code_enabled ?? false
  const [page, setPage] = useState(1)
  const { data, isLoading, isError } = useCustomFields(organization.id, {
    catalog_status: 'live',
    sorting: ['name'],
    page,
    limit: LIMIT,
  })
  const rows = data?.items ?? []
  const products = useProducts(
    organization.id,
    {
      custom_field_slug: rows.map((customField) => customField.slug),
      sorting: ['name'],
      limit: 100,
    },
    { enabled: rows.length > 0 },
  )
  const productNames = (slug: string) =>
    products.isPlaceholderData
      ? undefined
      : products.data?.items
          .filter((product) =>
            product.attached_custom_fields.some(
              (attached) => attached.custom_field.slug === slug,
            ),
          )
          .map((product) => product.name)

  const drawer = useModal()
  const [editingId, setEditingId] = useState<string>()
  const edit = (id: string) => {
    setEditingId(id)
    drawer.show()
  }
  const editing = rows.find((customField) => customField.id === editingId)

  const confirm = useModal()
  const [deleting, setDeleting] = useState<CustomField>()
  const deleteCustomField = useDeleteCustomField()
  const handleDelete = async () => {
    if (!deleting) return
    const { error } = await deleteCustomField.mutateAsync(deleting)
    if (!error && rows.length === 1 && page > 1) setPage(page - 1)
    toast(
      error
        ? {
            title: 'Custom field deletion failed',
            description: `Error deleting custom field ${deleting.name}: ${extractApiErrorMessage(error)}`,
          }
        : {
            title: 'Custom field deleted',
            description: `Custom field ${deleting.name} successfully deleted`,
          },
    )
  }

  return (
    <>
      <SectionTable
        title="Fields"
        titleSlot={titleSlot}
        aside={
          managedAsCode && (
            <Link
              href={`/dashboard/${organization.slug}/products/versions`}
              className="flex items-center gap-1.5"
            >
              <Box color="text-secondary">
                <Lock className="size-3.5" />
              </Box>
              <Text color="muted">Managed in code</Text>
            </Link>
          )
        }
        rows={rows}
        getRowId={(customField) => customField.id}
        isLoading={isLoading}
        pagination={{
          page,
          totalPages: data?.pagination.max_page ?? 1,
          onPageChange: setPage,
        }}
        onSelect={managedAsCode ? undefined : edit}
        empty={
          isError ? (
            <CondensedTableEmpty
              icon={TextCursorInput}
              title="Custom fields failed to load"
            />
          ) : (
            <CondensedTableEmpty
              icon={TextCursorInput}
              title="No custom fields yet"
              description={
                managedAsCode ? (
                  <ManagedAsCodeHint resource="custom fields" />
                ) : (
                  'Add one to ask customers for extra information at checkout.'
                )
              }
            />
          )
        }
        columns={[
          {
            id: 'name',
            header: 'Name',
            meta: { grow: 2, minWidth: 160, skeleton: [140, 200, 110] },
            cell: ({ row }) => <Text truncate>{row.original.name}</Text>,
          },
          {
            id: 'slug',
            header: 'Slug',
            meta: { grow: 1, minWidth: 120, skeleton: [96, 80] },
            cell: ({ row }) => (
              <Text monospace color="muted" truncate>
                {row.original.slug}
              </Text>
            ),
          },
          {
            id: 'type',
            header: 'Type',
            meta: { width: 128, skeleton: [64, 80] },
            cell: ({ row }) => (
              <CustomFieldTypeLabel type={row.original.type} />
            ),
          },
          {
            id: 'products',
            header: 'Asked on',
            meta: { grow: 2, minWidth: 140, skeleton: [120, 64] },
            cell: ({ row }) => (
              <Products
                names={productNames(row.original.slug)}
                isError={products.isError}
              />
            ),
          },
          {
            id: 'actions',
            header: '',
            meta: { width: 32, align: 'end' as const },
            cell: ({ row: { original: customField } }) => (
              <div onClick={(event) => event.stopPropagation()}>
                <ToolbarActionsMenu
                  groups={[
                    managedAsCode
                      ? []
                      : [
                          {
                            key: 'edit',
                            label: 'Edit custom field',
                            icon: <Pencil />,
                            onSelect: () => edit(customField.id),
                          },
                        ],
                    [
                      {
                        key: 'copy-slug',
                        label: 'Copy slug',
                        icon: <Copy />,
                        onSelect: () =>
                          void safeCopy(customField.slug).then(() =>
                            toast({ title: 'Slug copied' }),
                          ),
                      },
                    ],
                    managedAsCode
                      ? []
                      : [
                          {
                            key: 'delete',
                            label: 'Delete custom field',
                            icon: <Trash2 />,
                            onSelect: () => {
                              setDeleting(customField)
                              confirm.show()
                            },
                          },
                        ],
                  ]}
                />
              </div>
            ),
          },
        ]}
      />
      <InlineModal
        isShown={drawer.isShown && !managedAsCode}
        hide={drawer.hide}
        modalContent={
          editing ? (
            <UpdateCustomFieldModalContent
              key={editing.id}
              customField={editing}
              onCustomFieldUpdated={drawer.hide}
              hideModal={drawer.hide}
            />
          ) : null
        }
      />
      <ConfirmModal
        isShown={confirm.isShown}
        hide={confirm.hide}
        title={`Delete "${deleting?.name}"`}
        description="Deleting a custom field removes it from every product. Answers already collected stay on their orders."
        onConfirm={handleDelete}
        destructiveText="Yes, delete"
        destructive
      />
    </>
  )
}
