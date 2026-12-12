import { Grid, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'

const ROLES = ['Owner', 'Admin', 'Finance', 'Member'] as const

const PERMISSIONS: [string, boolean[]][] = [
  ['View products, customers and analytics', [true, true, true, true]],
  ['Manage orders, subscriptions and refunds', [true, true, true, true]],
  ['Manage products and customers', [true, true, false, true]],
  ['Ingest events', [true, true, false, true]],
  ['View balance, transactions and payouts', [true, true, true, false]],
  ['Manage payouts', [true, true, false, false]],
  ['Invite and remove members', [true, true, false, false]],
  ['Settings, webhooks and API keys', [true, true, false, false]],
]

const COLUMNS = {
  base: 'minmax(0, 1fr) repeat(4, 3.5rem)',
  md: 'minmax(0, 1fr) repeat(4, 7rem)',
}

const Mark = ({ allowed }: { allowed: boolean }) => (
  <Box
    width={8}
    height={8}
    borderRadius="full"
    backgroundColor={allowed ? 'background-inverse' : undefined}
    borderWidth={1}
    borderStyle="solid"
    borderColor="border-primary"
  />
)

export const RoleMatrix = () => (
  <Box role="table" flexDirection="column" width="100%">
    <Grid role="row" templateColumns={COLUMNS} paddingBottom="l">
      <Box role="columnheader" />
      {ROLES.map((role) => (
        <Box key={role} role="columnheader" justifyContent="center">
          <Text variant="body" as="span" color="muted">
            {role}
          </Text>
        </Box>
      ))}
    </Grid>
    {PERMISSIONS.map(([permission, allowed]) => (
      <Grid
        key={permission}
        role="row"
        templateColumns={COLUMNS}
        alignItems="center"
        paddingVertical="l"
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
      >
        <Box role="rowheader">
          <Text variant="heading-xxs" as="span" wrap="pretty">
            {permission}
          </Text>
        </Box>
        {allowed.map((value, index) => (
          <Box
            key={ROLES[index]}
            role="cell"
            justifyContent="center"
            aria-label={value ? 'Allowed' : 'Not allowed'}
          >
            <Mark allowed={value} />
          </Box>
        ))}
      </Grid>
    ))}
  </Box>
)
