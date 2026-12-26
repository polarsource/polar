import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { type Control, FormProvider, useForm, useWatch } from 'react-hook-form'
import { afterEach, describe, expect, it } from 'vitest'
import { UnitMaximumField } from './UnitMaximumField'
import { UnitTierEditor } from './UnitTierEditor'

type Tier = { bound: number | null; unit_amount: number }

type Values = {
  prices: { id: string; tiers: { type: string; tiers: Tier[] } }[]
}

const Tiers = ({ control }: { control: Control<Values> }) => (
  <pre data-testid="tiers">
    {JSON.stringify(useWatch({ control, name: 'prices.0.tiers.tiers' }))}
  </pre>
)

const Harness = ({ bounds }: { bounds: (number | null)[] }) => {
  const form = useForm<Values>({
    defaultValues: {
      prices: [
        {
          id: 'price_1',
          tiers: {
            type: 'volume',
            tiers: bounds.map((bound) => ({ bound, unit_amount: 1000 })),
          },
        },
      ],
    },
  })
  return (
    <FormProvider {...form}>
      <Tiers control={form.control} />
      <UnitTierEditor
        index={0}
        currency="usd"
        unitLabel="seat"
        unitLabelPlural="seats"
      />
      <UnitMaximumField index={0} unitLabelPlural="seats" />
    </FormProvider>
  )
}

const currentBounds = () =>
  (JSON.parse(screen.getByTestId('tiers').textContent!) as Tier[]).map(
    ({ bound }) => bound,
  )
const maximumInput = () =>
  screen.getByLabelText('Maximum seats') as HTMLInputElement
const addTier = () =>
  fireEvent.click(screen.getByRole('button', { name: 'Add tier' }))
const removeTier = (position: number) =>
  fireEvent.click(
    screen.getAllByRole('button', { name: /^Remove / }).at(position)!,
  )

describe('UnitTierEditor', () => {
  afterEach(cleanup)

  it.each([
    { bounds: [10, 250], added: [10, 20, 250] },
    { bounds: [250], added: [10, 250] },
    { bounds: [10, 15], added: [10, 14, 15] },
    { bounds: [10, null], added: [10, 20, null] },
  ])(
    'keeps the maximum of $bounds when adding then removing a tier',
    ({ bounds, added }) => {
      render(<Harness bounds={bounds} />)
      const maximum = maximumInput().value

      addTier()
      expect(currentBounds()).toEqual(added)
      expect(maximumInput().value).toBe(maximum)

      removeTier(-1)
      expect(currentBounds()).toEqual(bounds)
      expect(maximumInput().value).toBe(maximum)
    },
  )

  it('does not turn a tier threshold into a maximum', () => {
    render(<Harness bounds={[10, null]} />)

    removeTier(-1)

    expect(currentBounds()).toEqual([null])
  })

  it('keeps the maximum when removing an earlier tier', () => {
    render(<Harness bounds={[10, 50, 250]} />)

    removeTier(0)

    expect(currentBounds()).toEqual([50, 250])
  })
})
