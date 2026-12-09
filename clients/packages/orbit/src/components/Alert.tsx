import {
  CircleAlert,
  CircleCheck,
  Info,
  LoaderCircle,
  type LucideIcon,
  TriangleAlert,
  X,
} from '../icons'
import type { CSSProperties, ReactNode } from 'react'
import { Box } from './Box'
import { ButtonGroup, type ButtonGroupActions } from './ButtonGroup'
import { Grid } from './Grid'
import { GridItem } from './GridItem'
import type { TextColorToken } from '../tokens/semantics.stylex'
import { Text } from './Text'

export type AlertVariant = 'info' | 'warning' | 'danger' | 'success'

export type AlertSurface = 'secondary' | 'primary'

// The variant is the only styling lever: it picks the icon and its accent
// color so callers never reach for an icon or a color token.
const variantStyles: Record<
  AlertVariant,
  {
    icon: LucideIcon
    accentColor: TextColorToken
  }
> = {
  info: {
    icon: Info,
    accentColor: 'text-primary',
  },
  warning: {
    icon: TriangleAlert,
    accentColor: 'text-warning',
  },
  danger: {
    icon: CircleAlert,
    accentColor: 'text-danger',
  },
  success: {
    icon: CircleCheck,
    accentColor: 'text-success',
  },
}

export interface AlertProps {
  /**
   * Picks the icon and its accent color in one go. Use it to map the
   * alert to its meaning rather than styling icon and colors by hand.
   */
  variant?: AlertVariant
  /**
   * The background the alert is drawn on. Use `primary` when the alert sits
   * between cards on a secondary page background, so it matches them.
   */
  surface?: AlertSurface
  /**
   * The headline of the alert, in the default text color.
   */
  title: string
  /**
   * Supporting copy shown beneath the title. Accepts inline elements (links,
   * bold text, …), not just a plain string. Omit for a title-only alert.
   */
  description?: ReactNode
  /**
   * Swaps the variant icon for a spinner, for an alert whose subject is still
   * resolving. Colors and layout are unchanged.
   */
  loading?: boolean
  /**
   * Called when the dismiss button is pressed. Provide it to render a dismiss
   * button; omit it for a persistent alert.
   */
  onDismiss?: () => void
  /**
   * One or two call-to-action buttons, rendered bottom-right via ButtonGroup.
   * The first is the primary action, the second a quieter ghost button.
   */
  actions?: ButtonGroupActions
}

// A button has no Box equivalent, so the dismiss control is a native button
// with its chrome reset; the grid places it and the Box inside carries the
// visible icon, its color and the hover affordance.
const dismissResetStyle: CSSProperties = {
  display: 'inline-flex',
  padding: 0,
  border: 'none',
  background: 'none',
  cursor: 'pointer',
  color: 'inherit',
}

// Collapsing the color-bearing span to a flex box drops the inline-SVG baseline
// gap, so the icon's box is exactly its 16px and the grid can center it cleanly
// against the title.
const iconBoxStyle: CSSProperties = { display: 'flex' }

// Styling is intentionally closed: no `className` escape hatch. The variant
// picks the icon and accent color, the surface picks the background.
export const Alert = ({
  variant = 'info',
  surface = 'secondary',
  title,
  description,
  loading,
  onDismiss,
  actions,
}: AlertProps) => {
  const { icon: VariantIcon, accentColor } = variantStyles[variant]
  const Icon = loading ? LoaderCircle : VariantIcon

  return (
    <Grid
      templateColumns={onDismiss ? 'auto 1fr auto' : 'auto 1fr'}
      columnGap="m"
      rowGap="xs"
      alignItems="center"
      backgroundColor={`background-${surface}`}
      borderWidth={1}
      borderStyle="solid"
      borderColor="border-secondary"
      borderRadius="m"
      paddingVertical="l"
      paddingHorizontal="xl"
      flexGrow={1}
    >
      <Text as="span" color={accentColor} style={iconBoxStyle}>
        <Icon
          size={16}
          aria-hidden
          className={loading ? 'animate-spin' : undefined}
        />
      </Text>
      <Text fontWeight="medium" textWrap="pretty">
        {title}
      </Text>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss"
          style={dismissResetStyle}
        >
          <Box
            as="span"
            display="inline-flex"
            opacity={{ base: 0.6, hover: 1 }}
            transitionProperty="opacity"
            transitionDuration="fast"
          >
            <Text as="span" color="text-secondary" style={iconBoxStyle}>
              <X size={16} aria-hidden />
            </Text>
          </Box>
        </button>
      )}
      {description && (
        <GridItem colStart={2}>
          <Text color="text-secondary">{description}</Text>
        </GridItem>
      )}
      {actions && (
        <GridItem colStart={2} marginTop="l">
          <ButtonGroup actions={actions} size="sm" />
        </GridItem>
      )}
    </Grid>
  )
}
