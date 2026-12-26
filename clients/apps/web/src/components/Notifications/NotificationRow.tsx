import {
  useMarkInboxNotification,
  type InboxNotification,
} from '@/hooks/queries/notifications'
import { Button, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  ArrowLeftRight,
  AutorenewOutlined,
  Ban,
  Bell,
  BoltOutlined,
  Check,
  Circle,
  CodeOutlined,
  Gavel,
  Globe,
  GppMaybeOutlined,
  HourglassEmptyOutlined,
  KeyRound,
  Mail,
  MessageCircle,
  PersonAddAltOutlined,
  PersonRemoveOutlined,
  Shield,
  ShoppingBagOutlined,
  ShoppingCart,
  Wallet,
} from '@polar-sh/orbit/icons'
import PolarTimeAgo from '@polar-sh/ui/components/atoms/PolarTimeAgo'
import Link from 'next/link'
import type { ElementType } from 'react'

const TYPE_ICONS: Partial<Record<InboxNotification['type'], ElementType>> = {
  MaintainerNewProductSaleNotification: ShoppingBagOutlined,
  MaintainerNewPaidSubscriptionNotification: PersonAddAltOutlined,
  MaintainerSubscriptionRenewalNotification: AutorenewOutlined,
  MaintainerNewTrialNotification: HourglassEmptyOutlined,
  MaintainerSubscriptionCancellationNotification: PersonRemoveOutlined,
  MaintainerAccountCreditsGrantedNotification: BoltOutlined,
  MaintainerFileFlaggedMaliciousNotification: GppMaybeOutlined,
  organization_access_token_leaked: KeyRound,
  oauth2_leaked_token: KeyRound,
  domain_verification_lost: Globe,
  support_case_organization_new_message: MessageCircle,
  merchant_migration_switch_ready: ArrowLeftRight,
  organization_offboarded: Ban,
}

const CATEGORY_ICONS: Partial<Record<string, ElementType>> = {
  sales: ShoppingCart,
  disputes: Gavel,
  account: Wallet,
  security: Shield,
  developers: CodeOutlined,
}

const TARGET_PATHS: Partial<Record<string, (id: string) => string>> = {
  order: (id) => `sales/${id}`,
  subscription: (id) => `sales/subscriptions/${id}`,
  dispute: (id) => `sales/disputes/${id}`,
  webhook_endpoint: (id) => `settings/webhooks/endpoints/${id}`,
  merchant_migration: (id) => `settings/migrations/${id}`,
  support_case: () => 'finance/account',
  organization_domain: () => 'settings/domains',
}

const getHref = ({ target, organization }: InboxNotification) => {
  const path = target && TARGET_PATHS[target.kind]?.(target.id)
  return path && organization.slug
    ? `/dashboard/${organization.slug}/${path}`
    : undefined
}

export const NotificationRow = ({
  notification,
  showOrganization,
  onNavigate,
}: {
  notification: InboxNotification
  showOrganization: boolean
  onNavigate?: () => void
}) => {
  const mark = useMarkInboxNotification()
  const { id, title, subtitle, organization } = notification
  const unread = notification.read_at === null
  const href = getHref(notification)
  const organizationName = showOrganization
    ? (organization.name ?? organization.slug)
    : null
  const detail = [subtitle, organizationName].filter(Boolean).join(' · ')
  const Icon =
    TYPE_ICONS[notification.type] ??
    CATEGORY_ICONS[notification.category] ??
    Bell
  const toggleRead = () => {
    if (!mark.isPending) {
      mark.mutate({ id, read: unread })
    }
  }
  const toggleLabel = unread ? 'Mark as read' : 'Mark as unread'

  const content = (
    <Box alignItems="center" columnGap="m" padding="s">
      <Box
        width={32}
        height={32}
        flexShrink={0}
        alignItems="center"
        justifyContent="center"
        borderRadius="full"
        borderWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
        color="text-secondary"
      >
        <Icon style={{ width: 16, height: 16 }} aria-hidden="true" />
      </Box>
      <Box flexDirection="column" flex={1} minWidth={0}>
        <Box alignItems="center" columnGap="s">
          {unread && (
            <Box flexShrink={0} color="text-accent">
              <Circle size={6} fill="currentColor" aria-hidden="true" />
              <span className="sr-only">Unread</span>
            </Box>
          )}
          <Box display="block" flex={1} minWidth={0}>
            <Text truncate>{title}</Text>
          </Box>
          <Text variant="caption" color="muted" wrap="nowrap">
            <PolarTimeAgo date={new Date(notification.created_at)} />
          </Text>
        </Box>
        <Box display="block" minHeight={16} paddingRight="xl">
          <Text variant="caption" color="muted" truncate>
            {detail}
          </Text>
        </Box>
      </Box>
    </Box>
  )

  return (
    <li className="group">
      <Box
        display="block"
        position="relative"
        borderRadius="m"
        backgroundColor={href ? { hover: 'background-card' } : undefined}
      >
        {href ? (
          <Link
            href={href}
            onClick={() => {
              if (unread) {
                toggleRead()
              }
              onNavigate?.()
            }}
          >
            {content}
          </Link>
        ) : (
          content
        )}
        <Box position="absolute" right={2} bottom={2}>
          <Button
            className="size-7! p-0 opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 focus-visible:ring-offset-0 pointer-coarse:opacity-100"
            variant="ghost"
            aria-label={toggleLabel}
            title={toggleLabel}
            onClick={toggleRead}
          >
            {unread ? (
              <Check size={16} aria-hidden="true" />
            ) : (
              <Mail size={16} aria-hidden="true" />
            )}
          </Button>
        </Box>
      </Box>
    </li>
  )
}
