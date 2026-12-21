import { Upload } from '@/components/FileUpload/Upload'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { schemas, unwrap } from '@polar-sh/client'
import { useIsMutating, useMutation, useQuery } from '@tanstack/react-query'
import { defaultRetry } from './retry'

const ACTIVE_OPERATION_STATUSES = new Set(['pending', 'running'])

export const isActiveMigrationOperation = (
  operation?: schemas['MerchantMigrationOperation'] | null,
) =>
  operation != null &&
  !operation.stalled &&
  ACTIVE_OPERATION_STATUSES.has(operation.status)

export const useMerchantMigrations = (organizationId: string) =>
  useQuery({
    queryKey: ['merchantMigrations', { organizationId }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/merchant-migrations/', {
          params: { query: { organization_id: organizationId } },
        }),
      ),
    retry: defaultRetry,
    enabled: !!organizationId,
  })

export const useMerchantMigration = (id: string) =>
  useQuery({
    queryKey: ['merchantMigration', { id }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/merchant-migrations/{id}', {
          params: { path: { id } },
        }),
      ),
    retry: defaultRetry,
    enabled: !!id,
    refetchInterval: (query) =>
      isActiveMigrationOperation(query.state.data?.operation) ? 2000 : false,
  })

export const useCreateMerchantMigration = (organizationId: string) =>
  useMutation({
    mutationFn: (body: schemas['MerchantMigrationCreate']) =>
      api.POST('/v1/merchant-migrations/', { body }),
    onSuccess: (result) => {
      if (result.error) {
        return
      }
      // Create queues the pre-check, so seeding the row lets the detail page
      // open straight onto the running read and start polling.
      getQueryClient().setQueryData(
        ['merchantMigration', { id: result.data.id }],
        result.data,
      )
      getQueryClient().invalidateQueries({
        queryKey: ['merchantMigrations', { organizationId }],
      })
    },
  })

// The listing and its counts live behind separate keys but are one unit.
export const invalidateMigrationRecords = (id: string) => {
  const client = getQueryClient()
  client.invalidateQueries({ queryKey: ['merchantMigration', { id }] })
  client.invalidateQueries({ queryKey: ['merchantMigrationRecords', { id }] })
  client.invalidateQueries({
    queryKey: ['merchantMigrationRecordSummary', { id }],
  })
}

export const useRunMerchantMigrationPrecheck = (id: string) =>
  useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/v1/merchant-migrations/{id}/precheck', {
          params: { path: { id } },
        }),
      ),
    onSuccess: (migration) => {
      getQueryClient().setQueryData(['merchantMigration', { id }], migration)
    },
  })

interface ImportOptions {
  recordIds?: string[]
  excludeRecordIds?: string[]
}

// Not `unwrap` like its neighbours: that reads `message`, the API reports
// `detail`, and these surface the server's wording to the merchant. Takes the
// request, not its result: a rejected fetch (offline, DNS) would otherwise put
// the browser's own wording on screen instead of the fallback.
const dataOrThrow = async <T>(
  request: Promise<{ data?: T; error?: { detail?: unknown } }>,
  fallback: string,
): Promise<T> => {
  const result = await request.catch(() => null)
  if (!result || result.error || result.data === undefined) {
    throw new Error(extractApiErrorMessage(result?.error ?? {}, fallback))
  }
  return result.data
}

export const useImportMerchantMigrationCatalog = (id: string) =>
  useMutation({
    mutationFn: (options: ImportOptions = {}) =>
      dataOrThrow(
        api.POST('/v1/merchant-migrations/{id}/import', {
          params: { path: { id } },
          body: {
            ...(options.recordIds ? { record_ids: options.recordIds } : {}),
            ...(options.excludeRecordIds
              ? { exclude_record_ids: options.excludeRecordIds }
              : {}),
          },
        }),
        'Something went wrong. Please try again.',
      ),
    onSuccess: (migration) => {
      // An older API returned the import report. Only the migration row is safe
      // to cache; anything else is refetched.
      if (migration.id === id) {
        getQueryClient().setQueryData(['merchantMigration', { id }], migration)
        return
      }
      invalidateMigration(id)
    },
  })

const panTransferKey = (id: string) => ['merchantMigrationPanTransfer', { id }]

export const usePanTransfer = (id: string) =>
  useQuery({
    queryKey: panTransferKey(id),
    queryFn: () =>
      unwrap(
        api.GET('/v1/merchant-migrations/{id}/pan-transfer', {
          params: { path: { id } },
        }),
      ),
    retry: defaultRetry,
    enabled: !!id,
  })

// The list card draws its own position from the migration, so it goes stale
// alongside the detail view on every write.
const invalidateMigration = (id: string) => {
  getQueryClient().invalidateQueries({
    queryKey: ['merchantMigration', { id }],
  })
  getQueryClient().invalidateQueries({ queryKey: ['merchantMigrations'] })
}

// Written straight into the cache: waiting for a refetch leaves the finished
// step on screen with its button live, long enough to submit it twice.
const syncPanTransfer = (
  id: string,
  checklist: schemas['PanTransferChecklist'],
) => {
  getQueryClient().setQueryData(panTransferKey(id), checklist)
  invalidateMigration(id)
}

// A step can move from the backoffice or another tab, so a conflict means our
// view is stale. Refetch the migration too: the page picks its view from it,
// and otherwise the start button stays live and keeps failing the same way.
const panTransferHandlers = (id: string) => ({
  onSuccess: (checklist: schemas['PanTransferChecklist']) =>
    syncPanTransfer(id, checklist),
  onError: () => {
    getQueryClient().invalidateQueries({ queryKey: panTransferKey(id) })
    invalidateMigration(id)
  },
})

// Keyed on the operation too: the list says which benefits exist, and that only
// changes when a set-up run moves on.
export const useMigrationBenefits = (
  id: string,
  operation: schemas['MerchantMigrationOperation'] | null | undefined,
  enabled: boolean,
) =>
  useQuery({
    queryKey: [
      'merchantMigrationBenefits',
      { id, operation: `${operation?.kind}:${operation?.status}` },
    ],
    queryFn: () =>
      unwrap(
        api.GET('/v1/merchant-migrations/{id}/benefits', {
          params: { path: { id } },
        }),
      ),
    retry: defaultRetry,
    enabled: enabled && !!id,
  })

export const useSetUpMigrationBenefits = (id: string) =>
  useMutation({
    mutationFn: (body: schemas['MerchantMigrationBenefitsCreate']) =>
      dataOrThrow(
        api.POST('/v1/merchant-migrations/{id}/benefits', {
          params: { path: { id } },
          body,
        }),
        "We couldn't set up these benefits. Please try again.",
      ),
    onSuccess: (migration) => {
      getQueryClient().setQueryData(['merchantMigration', { id }], migration)
      // The run ends on `done` like the import before it, so the list read
      // before it would otherwise be reused.
      getQueryClient().invalidateQueries({
        queryKey: ['merchantMigrationBenefits', { id }],
      })
      invalidateMigration(id)
    },
  })

const uploadDownloadable = (
  organization: schemas['Organization'],
  file: File,
  onProgress: (fraction: number) => void,
) =>
  new Promise<{ id: string }>((resolve, reject) => {
    new Upload({
      service: 'downloadable',
      organization,
      file,
      onFileProcessing: () => {},
      onFileCreate: () => {},
      onFileUploadProgress: (_file, uploaded) =>
        onProgress(Math.min(uploaded / file.size, 1)),
      onFileUploaded: resolve,
      onFileUploadError: () =>
        reject(new Error("We couldn't upload this file. Please try again.")),
    }).run()
  })

// Uploads the file, then puts it on the benefit the source refused it for.
export const useAddMissingMigrationFile = (
  id: string,
  organization: schemas['Organization'],
) =>
  useMutation({
    mutationFn: async ({
      benefitId,
      file,
      onProgress,
    }: {
      benefitId: string
      file: File
      onProgress: (fraction: number) => void
    }) => {
      const uploaded = await uploadDownloadable(organization, file, onProgress)
      return dataOrThrow(
        api.POST('/v1/merchant-migrations/{id}/benefits/files', {
          params: { path: { id } },
          body: { benefit_id: benefitId, file_id: uploaded.id },
        }),
        "We couldn't add this file. Please try again.",
      )
    },
    onSuccess: (benefits) => {
      getQueryClient().setQueriesData(
        { queryKey: ['merchantMigrationBenefits', { id }] },
        benefits,
      )
      invalidateMigrationRecords(id)
    },
  })

export const useStartPanTransfer = (id: string) =>
  useMutation({
    mutationFn: () =>
      dataOrThrow(
        api.POST('/v1/merchant-migrations/{id}/pan-transfer', {
          params: { path: { id } },
        }),
        "We couldn't start the card transfer.",
      ),
    ...panTransferHandlers(id),
  })

export const useFinishMerchantMigration = (id: string) =>
  useMutation({
    mutationFn: () =>
      dataOrThrow(
        api.POST('/v1/merchant-migrations/{id}/finish', {
          params: { path: { id } },
        }),
        "We couldn't finish this migration. Please try again.",
      ),
    onSuccess: (migration) => {
      getQueryClient().setQueryData(['merchantMigration', { id }], migration)
      invalidateMigration(id)
    },
  })

export const useCompletePanTransferStep = (id: string) =>
  useMutation({
    mutationFn: ({
      key,
      inputs,
    }: {
      key: string
      inputs: Record<string, string>
    }) =>
      dataOrThrow(
        api.POST(
          '/v1/merchant-migrations/{id}/pan-transfer/steps/{key}/complete',
          { params: { path: { id, key } }, body: { inputs } },
        ),
        "We couldn't save this step.",
      ),
    ...panTransferHandlers(id),
  })

export const useMigrationRecords = (
  id: string,
  params: {
    entity?: schemas['PrecheckEntity']
    status?: schemas['PrecheckRecordStatus']
    reasonLevel?: schemas['PrecheckReasonLevel']
    importStatus?: schemas['MerchantMigrationRecordStatus']
    excludeImportStatus?: schemas['MerchantMigrationRecordStatus']
    cutoverStatus?: schemas['MerchantMigrationCutoverStatus']
    dependenciesImported?: boolean
    page: number
    limit: number
  },
  refetchInterval?: number | false,
) =>
  useQuery({
    queryKey: ['merchantMigrationRecords', { id, ...params }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/merchant-migrations/{id}/records', {
          params: {
            path: { id },
            query: {
              ...(params.entity ? { entity: params.entity } : {}),
              ...(params.status ? { status: params.status } : {}),
              ...(params.reasonLevel
                ? { reason_level: params.reasonLevel }
                : {}),
              ...(params.importStatus
                ? { import_status: params.importStatus }
                : {}),
              ...(params.excludeImportStatus
                ? { exclude_import_status: params.excludeImportStatus }
                : {}),
              ...(params.cutoverStatus
                ? { cutover_status: params.cutoverStatus }
                : {}),
              ...(params.dependenciesImported !== undefined
                ? { dependencies_imported: params.dependenciesImported }
                : {}),
              page: params.page,
              limit: params.limit,
            },
          },
        }),
      ),
    retry: defaultRetry,
    enabled: !!id,
    refetchInterval: refetchInterval ?? false,
  })

const switchKey = (id: string) => ['merchantMigrationSwitch', { id }]

export const useMigrationSwitch = (id: string) =>
  useQuery({
    queryKey: switchKey(id),
    queryFn: () =>
      unwrap(
        api.GET('/v1/merchant-migrations/{id}/cutover', {
          params: { path: { id } },
        }),
      ),
    retry: defaultRetry,
    enabled: !!id,
    refetchInterval: (query) => (query.state.data?.running ? 3000 : false),
  })

export const useStartMigrationSwitch = (id: string) =>
  useMutation({
    mutationFn: (options: ImportOptions = {}) =>
      dataOrThrow(
        api.POST('/v1/merchant-migrations/{id}/cutover', {
          params: { path: { id } },
          body: {
            ...(options.recordIds ? { record_ids: options.recordIds } : {}),
            ...(options.excludeRecordIds
              ? { exclude_record_ids: options.excludeRecordIds }
              : {}),
          },
        }),
        "We couldn't switch these subscriptions.",
      ),
    onSuccess: (report) => {
      getQueryClient().setQueryData(switchKey(id), report)
      invalidateMigrationRecords(id)
    },
  })

export const useMerchantMigrationRecordSummary = (
  id: string,
  refetchInterval?: number | false,
) =>
  useQuery({
    queryKey: ['merchantMigrationRecordSummary', { id }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/merchant-migrations/{id}/records/summary', {
          params: { path: { id } },
        }),
      ),
    retry: defaultRetry,
    enabled: !!id,
    refetchInterval: refetchInterval ?? false,
  })

const setTaxBehaviorKey = (id: string) => ['setMigrationTaxBehavior', { id }]

export const useSetMigrationTaxBehavior = (id: string) =>
  useMutation({
    mutationKey: setTaxBehaviorKey(id),
    mutationFn: (taxBehavior: schemas['TaxBehavior']) =>
      dataOrThrow(
        api.POST('/v1/merchant-migrations/{id}/records/tax-behavior', {
          params: { path: { id } },
          body: { tax_behavior: taxBehavior },
        }),
        "We couldn't update the tax setting.",
      ),
    onSuccess: () => {
      invalidateMigrationRecords(id)
    },
  })

export const useIsSettingMigrationTaxBehavior = (id: string) =>
  useIsMutating({ mutationKey: setTaxBehaviorKey(id) }) > 0

export const useUpdateMigrationRecord = (id: string) =>
  useMutation({
    mutationFn: ({
      recordId,
      update,
    }: {
      recordId: string
      update: schemas['MerchantMigrationRecordUpdate']
    }) =>
      dataOrThrow(
        api.PATCH('/v1/merchant-migrations/{id}/records/{record_id}', {
          params: { path: { id, record_id: recordId } },
          body: update,
        }),
        "We couldn't save the migration record.",
      ),
    onSuccess: () => {
      invalidateMigrationRecords(id)
    },
  })

const updateMigrationKey = (id: string) => ['updateMerchantMigration', { id }]

export const useUpdateMerchantMigration = (id: string) =>
  useMutation({
    mutationKey: updateMigrationKey(id),
    mutationFn: (update: schemas['MerchantMigrationUpdate']) =>
      dataOrThrow(
        api.PATCH('/v1/merchant-migrations/{id}', {
          params: { path: { id } },
          body: update,
        }),
        "We couldn't save what to import.",
      ),
    onSuccess: () => {
      invalidateMigrationRecords(id)
    },
  })

export const useIsUpdatingMerchantMigration = (id: string) =>
  useIsMutating({ mutationKey: updateMigrationKey(id) }) > 0
