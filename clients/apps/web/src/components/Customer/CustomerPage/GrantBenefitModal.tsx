'use client'

import { benefitsDisplayNames } from '@/components/Benefit/utils'
import { useModal } from '@/components/Modal/useModal'
import { toast } from '@/components/Toast/use-toast'
import { useBenefits, useCreateBenefitGrant } from '@/hooks/queries/benefits'
import { useMembers } from '@/hooks/queries/members'
import { extractApiErrorMessage } from '@/utils/api/errors'
import { enums, schemas } from '@polar-sh/client'
import { Button, InlineModal, InlineModalHeader, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { Combobox } from '@polar-sh/ui/components/atoms/Combobox'
import { useDeferredValue, useEffect, useState } from 'react'

const manualBenefitTypes = enums.benefitTypeValues.filter(
  (type) => type !== 'meter_credit',
)

export const GrantBenefitModal = ({
  customer,
}: {
  customer: schemas['Customer']
}) => {
  const { isShown, show, hide } = useModal()

  return (
    <>
      <Button size="sm" onClick={show}>
        Grant benefit
      </Button>
      <InlineModal
        isShown={isShown}
        hide={hide}
        modalContent={<GrantBenefitForm customer={customer} onClose={hide} />}
      />
    </>
  )
}

const GrantBenefitForm = ({
  customer,
  onClose,
}: {
  customer: schemas['Customer']
  onClose: () => void
}) => {
  const [benefitQuery, setBenefitQuery] = useState('')
  const deferredBenefitQuery = useDeferredValue(benefitQuery.trim())
  const [memberQuery, setMemberQuery] = useState('')
  const [benefit, setBenefit] = useState<schemas['Benefit'] | null>(null)
  const [member, setMember] = useState<schemas['Member'] | null>(null)
  const [error, setError] = useState<string>()
  const isTeam = customer.type === 'team'

  const benefits = useBenefits(customer.organization_id, {
    query: deferredBenefitQuery || undefined,
    type: manualBenefitTypes,
    sorting: ['description'],
    limit: 100,
  })
  const benefitOptions = benefits.data?.items ?? []

  const members = useMembers(isTeam ? customer.id : '', { limit: 100 })
  const {
    hasNextPage,
    isFetchingNextPage,
    isFetchNextPageError,
    fetchNextPage,
  } = members
  useEffect(() => {
    if (hasNextPage && !isFetchingNextPage && !isFetchNextPageError) {
      void fetchNextPage()
    }
  }, [hasNextPage, isFetchingNextPage, isFetchNextPageError, fetchNextPage])
  const normalizedMemberQuery = memberQuery.trim().toLowerCase()
  const memberOptions = (
    members.data?.pages.flatMap((page) => page.items) ?? []
  ).filter((m) => m.email.toLowerCase().includes(normalizedMemberQuery))

  const grant = useCreateBenefitGrant()
  const canSubmit = !!benefit && (!isTeam || !!member) && !grant.isPending

  return (
    <Box flexDirection="column" overflowY="auto">
      <InlineModalHeader hide={onClose}>
        <h2 className="text-xl">Grant Benefit</h2>
      </InlineModalHeader>
      <Box
        as="form"
        flexDirection="column"
        rowGap="xl"
        paddingHorizontal="2xl"
        paddingBottom="3xl"
        onSubmit={(event) => {
          event.preventDefault()
          if (!canSubmit || !benefit) return
          setError(undefined)
          grant.mutate(
            {
              customer_id: customer.id,
              benefit_id: benefit.id,
              member_id: isTeam ? member?.id : undefined,
            },
            {
              onSuccess: ({ error }) => {
                if (error) {
                  setError(extractApiErrorMessage(error))
                  return
                }
                toast({ title: 'Benefit grant requested' })
                onClose()
              },
              onError: () =>
                setError('Could not grant the benefit. Try again.'),
            },
          )
        }}
      >
        <Text color="text-secondary">
          Choose a benefit to grant without a purchase.
        </Text>
        <Box flexDirection="column" rowGap="s">
          <Text as="span">Benefit</Text>
          <Combobox
            items={benefitOptions}
            value={benefit?.id ?? null}
            selectedItem={benefit}
            onChange={(id) =>
              setBenefit(benefitOptions.find((b) => b.id === id) ?? null)
            }
            onQueryChange={setBenefitQuery}
            getItemValue={(b) => b.id}
            getItemLabel={(b) => b.description}
            renderItem={(b) => (
              <>
                {b.description} · {benefitsDisplayNames[b.type]}
              </>
            )}
            isLoading={benefits.isLoading}
            placeholder="Select a benefit"
            searchPlaceholder="Search benefits…"
            emptyLabel="No eligible benefits found"
            disabled={grant.isPending}
          />
          {benefits.isError && (
            <Text fontSize={1} lineHeight="snug" role="alert">
              Could not load benefits.
            </Text>
          )}
        </Box>
        {isTeam && (
          <Box flexDirection="column" rowGap="s">
            <Text as="span">Member</Text>
            <Combobox
              items={memberOptions}
              value={member?.id ?? null}
              selectedItem={member}
              onChange={(id) =>
                setMember(memberOptions.find((m) => m.id === id) ?? null)
              }
              onQueryChange={setMemberQuery}
              getItemValue={(m) => m.id}
              getItemLabel={(m) => m.email}
              isLoading={members.isLoading}
              placeholder="Select a member"
              searchPlaceholder="Search members…"
              emptyLabel="No members found"
              disabled={grant.isPending}
            />
            {members.isError && (
              <Text fontSize={1} lineHeight="snug" role="alert">
                Could not load members.
              </Text>
            )}
          </Box>
        )}
        {error && (
          <Text fontSize={1} lineHeight="snug" role="alert">
            {error}
          </Text>
        )}
        <Box columnGap="s">
          <Button type="submit" disabled={!canSubmit} loading={grant.isPending}>
            Grant Benefit
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={onClose}
            disabled={grant.isPending}
          >
            Cancel
          </Button>
        </Box>
      </Box>
    </Box>
  )
}
