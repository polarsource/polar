import { getQueryClient } from '@/utils/api/query'
import { api } from '@/utils/client'
import { schemas, unwrap } from '@polar-sh/client'
import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
} from '@tanstack/react-query'
import { defaultRetry } from './retry'

export const useLiveCatalog = (organizationId: string, enabled: boolean) =>
  useQuery({
    queryKey: ['catalogs', 'live', { organizationId }],
    queryFn: async () => {
      const data = await unwrap(
        api.GET('/v1/catalogs/', {
          params: {
            query: {
              organization_id: organizationId,
              status: 'live',
              limit: 1,
            },
          },
        }),
      )
      return data.items[0] ?? null
    },
    retry: defaultRetry,
    // Catalogs are published from the CLI, so refetch on every refocus
    staleTime: 0,
    enabled,
  })

export const useCatalogVersionLabels = (
  organization: schemas['Organization'],
) =>
  useQuery({
    queryKey: [
      'catalogs',
      'version_labels',
      { organizationId: organization.id },
    ],
    queryFn: async () => {
      const data = await unwrap(
        api.GET('/v1/catalogs/', {
          params: {
            query: {
              organization_id: organization.id,
              status: ['live', 'archived', 'draft'],
              limit: 100,
            },
          },
        }),
      )
      return new Map(
        data.items.map(({ id, name, status, published_at }) => [
          id,
          { name, status, published_at },
        ]),
      )
    },
    retry: defaultRetry,
    enabled: !!organization.feature_settings?.config_as_code_enabled,
  })

export const useCatalog = (id: string | null | undefined) =>
  useQuery({
    queryKey: ['catalogs', { id }],
    queryFn: () =>
      unwrap(api.GET('/v1/catalogs/{id}', { params: { path: { id: id! } } })),
    retry: defaultRetry,
    enabled: !!id,
  })

export const useCatalogs = (
  organizationId: string,
  page: number,
  limit: number,
) =>
  useQuery({
    queryKey: ['catalogs', 'list', { organizationId, page, limit }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/catalogs/', {
          params: {
            query: {
              organization_id: organizationId,
              status: ['live', 'archived', 'draft'],
              page,
              limit,
            },
          },
        }),
      ),
    retry: defaultRetry,
    // Catalogs are published from the CLI, so refetch on every refocus
    staleTime: 0,
  })

// A publish puts a version at the front while pages load, so one can come
// back twice.
export const uniqueCatalogs = (
  pages: schemas['ListResource_Catalog_'][],
): schemas['Catalog'][] => [
  ...new Map(
    pages.flatMap((page) => page.items.map((item) => [item.id, item])),
  ).values(),
]

// Every version, newest first, a page at a time as the list scrolls.
export const useInfiniteCatalogs = (organizationId: string, limit = 30) =>
  useInfiniteQuery({
    queryKey: ['catalogs', 'list', 'infinite', { organizationId, limit }],
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/v1/catalogs/', {
          params: {
            query: {
              organization_id: organizationId,
              status: ['live', 'archived', 'draft'],
              page: pageParam,
              limit,
            },
          },
        }),
      ),
    initialPageParam: 1,
    getNextPageParam: (lastPage, _allPages, lastPageParam) =>
      lastPageParam < lastPage.pagination.max_page
        ? lastPageParam + 1
        : undefined,
    retry: defaultRetry,
    // Catalogs are published from the CLI, so refetch on every refocus
    staleTime: 0,
  })

const catalogConfigQuery = (
  organizationId: string,
  catalogId: string | null | undefined,
) => ({
  queryKey: ['catalogs', 'config', { id: catalogId }],
  queryFn: () =>
    unwrap(
      api.GET('/v1/config/', {
        params: {
          query: { organization_id: organizationId, catalog_id: catalogId },
        },
      }),
    ),
  retry: defaultRetry,
})

export const useCatalogConfig = (
  organizationId: string,
  catalogId: string | null | undefined,
) =>
  useQuery({
    ...catalogConfigQuery(organizationId, catalogId),
    enabled: !!catalogId,
  })

export const useRemovedCatalogItems = (
  organizationId: string,
  enabled = true,
) =>
  useQuery({
    queryKey: ['catalogs', 'removed', { organizationId }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/catalogs/removed', {
          params: { query: { organization_id: organizationId } },
        }),
      ),
    retry: defaultRetry,
    staleTime: 0,
    enabled,
  })

// Newest first, a page at a time.
export const useCatalogMigrations = (organizationId: string) =>
  useInfiniteQuery({
    queryKey: ['catalogs', 'migrations', { organizationId }],
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/v1/catalogs/migrations/', {
          params: {
            query: { organization_id: organizationId, page: pageParam },
          },
        }),
      ),
    initialPageParam: 1,
    getNextPageParam: (lastPage, _allPages, lastPageParam) =>
      lastPageParam < lastPage.pagination.max_page
        ? lastPageParam + 1
        : undefined,
    // The newest migration comes first; poll until it finishes.
    refetchInterval: (query) =>
      query.state.data?.pages[0]?.items[0]?.status === 'running' ? 3000 : false,
    retry: defaultRetry,
    staleTime: 0,
  })

export const usePublishCatalog = () =>
  useMutation({
    mutationFn: ({ id, name }: { id: string; name?: string }) =>
      api.POST('/v1/catalogs/{id}/publish', {
        params: { path: { id } },
        body: name ? { name } : undefined,
      }),
    onSuccess: (result) => {
      if (result.error) {
        return
      }
      // Publishing changes which product, benefit and meter rows are current,
      // and repoints checkout links to the new products
      const queryClient = getQueryClient()
      for (const queryKey of [
        ['catalogs'],
        ['products'],
        ['benefits'],
        ['meters'],
        ['infinite', 'benefits'],
        ['infinite', 'meters'],
        ['checkout_links'],
      ]) {
        queryClient.invalidateQueries({ queryKey })
      }
    },
  })

export const useCatalogMigration = (id: string | null) =>
  useQuery({
    queryKey: ['catalogs', 'migrations', { id }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/catalogs/migrations/{id}', {
          params: { path: { id: id ?? '' } },
        }),
      ),
    retry: defaultRetry,
    enabled: !!id,
  })

export const useLatestCatalogMigration = (organizationId: string) =>
  useQuery({
    queryKey: ['catalogs', 'migrations', 'latest', { organizationId }],
    queryFn: async () => {
      const data = await unwrap(
        api.GET('/v1/catalogs/migrations/', {
          params: { query: { organization_id: organizationId, limit: 1 } },
        }),
      )
      return data.items[0] ?? null
    },
    retry: defaultRetry,
    staleTime: 0,
    refetchInterval: ({ state }) =>
      state.data?.status === 'running' ? 2000 : false,
  })

export const useOutdatedCatalogSummary = (
  organizationId: string,
  enabled: boolean,
) =>
  useQuery({
    queryKey: ['catalogs', 'outdated', { organizationId }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/catalogs/outdated', {
          params: { query: { organization_id: organizationId } },
        }),
      ),
    retry: defaultRetry,
    staleTime: 0,
    enabled,
  })

export const useOutdatedSubscriptions = (
  organizationId: string,
  outcome: schemas['OutdatedSubscriptionOutcome'],
  page: number,
  limit: number,
) =>
  useQuery({
    queryKey: [
      'catalogs',
      'outdated',
      'subscriptions',
      { organizationId, outcome, page, limit },
    ],
    queryFn: () =>
      unwrap(
        api.GET('/v1/catalogs/outdated/subscriptions', {
          params: {
            query: { organization_id: organizationId, outcome, page, limit },
          },
        }),
      ),
    placeholderData: keepPreviousData,
    retry: defaultRetry,
  })

export const useStartCatalogMigration = (organizationId: string) =>
  useMutation({
    mutationFn: () =>
      api.POST('/v1/catalogs/migrations/', {
        body: { organization_id: organizationId, dry_run: false },
      }),
    onSuccess: (result) => {
      const queryClient = getQueryClient()
      const latestKey = ['catalogs', 'migrations', 'latest', { organizationId }]
      queryClient.invalidateQueries({
        queryKey: ['catalogs', 'migrations', { organizationId }],
      })
      if (result.error) {
        // Most likely one is already running, e.g. started from the CLI
        queryClient.invalidateQueries({ queryKey: latestKey })
        return
      }
      if (!('dry_run' in result.data)) {
        queryClient.setQueryData(latestKey, result.data)
      }
      queryClient.removeQueries({
        queryKey: ['catalogs', 'outdated', { organizationId }],
      })
      queryClient.invalidateQueries({ queryKey: ['subscriptions'] })
    },
  })

export const useUpdateCatalog = (id: string) =>
  useMutation({
    mutationFn: (body: schemas['CatalogUpdate']) =>
      api.PATCH('/v1/catalogs/{id}', { params: { path: { id } }, body }),
    onSuccess: (result) => {
      if (result.error) {
        return
      }
      getQueryClient().invalidateQueries({ queryKey: ['catalogs'] })
    },
  })

const fetchAllPages = async <T>(
  fetchPage: (
    page: number,
  ) => Promise<{ items: T[]; pagination: { max_page: number } }>,
) => {
  const items: T[] = []
  for (let page = 1; ; page++) {
    const data = await fetchPage(page)
    items.push(...data.items)
    if (page >= data.pagination.max_page) return items
  }
}

// What the first catalog version is made of: archived products are left out.
export const useCatalogSetupResources = (
  organizationId: string,
  enabled: boolean,
) =>
  useQuery({
    queryKey: ['catalogs', 'setup', { organizationId }],
    queryFn: async () => {
      const query = { organization_id: organizationId, limit: 100 }
      const [meters, benefits, products] = await Promise.all([
        fetchAllPages((page) =>
          unwrap(
            api.GET('/v1/meters/', { params: { query: { ...query, page } } }),
          ),
        ),
        fetchAllPages((page) =>
          unwrap(
            api.GET('/v1/benefits/', { params: { query: { ...query, page } } }),
          ),
        ),
        fetchAllPages((page) =>
          unwrap(
            api.GET('/v1/products/', {
              params: { query: { ...query, is_archived: false, page } },
            }),
          ),
        ),
      ])
      return { meters, benefits, products }
    },
    retry: defaultRetry,
    staleTime: 0,
    enabled,
  })

export const useEnableCatalogVersioning = () =>
  useMutation({
    mutationFn: (body: schemas['CatalogEnable']) =>
      api.POST('/v1/catalogs/enable', { body }),
    onSuccess: (result) => {
      if (result.error) {
        return
      }
      const queryClient = getQueryClient()
      for (const queryKey of [
        ['catalogs'],
        ['products'],
        ['benefits'],
        ['meters'],
        ['infinite', 'benefits'],
        ['infinite', 'meters'],
      ]) {
        queryClient.invalidateQueries({ queryKey })
      }
    },
  })
