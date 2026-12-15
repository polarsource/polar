'use client'

import { toast } from '@/components/Toast/use-toast'
import {
  useCreateFederationPolicy,
  useUpdateFederationPolicy,
} from '@/hooks/queries'
import {
  extractApiErrorMessage,
  isSessionNotFreshError,
  setValidationErrors,
} from '@/utils/api/errors'
import { enums, schemas } from '@polar-sh/client'
import { Button, Input, InlineModalHeader, Text } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@polar-sh/ui/components/ui/form'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { ScopePicker } from '../ScopePicker'
import {
  FEDERATION_POLICY_PRESETS,
  FederationPolicyPreset,
  getFederationPolicyPreset,
} from './federationPolicyPresets'
import { FederationPolicyProviderTiles } from './FederationPolicyProviders'
import { FederationPolicySnippet } from './FederationPolicySnippet'
import {
  FederationPolicyStep,
  FederationPolicyStepState,
} from './FederationPolicyStep'
import { FederationPolicySubjectInput } from './FederationPolicySubjectInput'

type FederationPolicyFormValues = schemas['FederationPolicyCreate']

const WORKLOAD_FIELDS = ['issuer', 'subject', 'audience'] as const

export const FederationPolicyModal = ({
  organization,
  policy,
  hide,
}: {
  organization: schemas['Organization']
  policy?: schemas['FederationPolicy']
  hide: () => void
}) => {
  const [preset, setPreset] = useState(() =>
    policy
      ? getFederationPolicyPreset(policy.issuer)
      : FEDERATION_POLICY_PRESETS[0],
  )
  const [current, setCurrent] = useState(policy ? 1 : 0)
  const [furthest, setFurthest] = useState(policy ? 2 : 0)
  const [created, setCreated] = useState<schemas['FederationPolicy']>()

  const form = useForm<FederationPolicyFormValues>({
    defaultValues: {
      issuer: policy?.issuer ?? preset.issuer ?? '',
      subject: policy?.subject ?? '',
      audience: policy?.audience ?? 'polar',
      scopes: (policy?.scopes ?? []) as schemas['AvailableScope'][],
    },
  })
  const { control, handleSubmit, setError, setValue, trigger, getFieldState } =
    form
  const [issuer, subject, scopes] = useWatch({
    control,
    name: ['issuer', 'subject', 'scopes'],
  })

  const createPolicy = useCreateFederationPolicy(organization.id)
  const updatePolicy = useUpdateFederationPolicy(
    organization.id,
    policy?.id ?? '',
  )
  const mutation = policy ? updatePolicy : createPolicy

  const goTo = (step: number) => {
    setCurrent(step)
    setFurthest((value) => Math.max(value, step))
  }

  const onPickProvider = (next: FederationPolicyPreset) => {
    if (next.value !== preset.value) {
      setPreset(next)
      setValue('issuer', next.issuer ?? '')
      setValue('subject', '')
    }
    goTo(1)
  }

  const onContinue = async () => {
    if (await trigger([...WORKLOAD_FIELDS])) goTo(2)
  }

  const onSubmit = async (values: FederationPolicyFormValues) => {
    const { data, error } = await mutation.mutateAsync(values)
    if (error) {
      if (isSessionNotFreshError(error)) return
      if (Array.isArray(error.detail)) {
        setValidationErrors(error.detail, setError)
        if (WORKLOAD_FIELDS.some((field) => getFieldState(field).invalid)) {
          setCurrent(1)
        }
      }
      toast({
        title: policy
          ? 'Could not update federation policy'
          : 'Could not add federation policy',
        description: extractApiErrorMessage(error),
      })
      return
    }
    toast({
      title: policy ? 'Federation policy updated' : 'Federation policy added',
    })
    if (policy) hide()
    else setCreated(data)
  }

  const stateOf = (step: number): FederationPolicyStepState =>
    created || (step !== current && step <= furthest)
      ? 'done'
      : step === current
        ? 'current'
        : 'upcoming'
  const changeTo = (step: number) => (created ? undefined : () => goTo(step))

  return (
    <>
      <InlineModalHeader hide={hide}>
        <Text variant="heading-xxs" as="h2">
          {policy ? 'Edit federation policy' : 'Add federation policy'}
        </Text>
      </InlineModalHeader>
      <Box
        flexDirection="column"
        gap="2xl"
        paddingHorizontal="2xl"
        paddingBottom="2xl"
      >
        <Form {...form}>
          <form
            onSubmit={(event) => {
              event.preventDefault()
              if (current === 2) handleSubmit(onSubmit)()
              else if (current === 1) onContinue()
            }}
          >
            <Box as="ol" flexDirection="column">
              <FederationPolicyStep
                title="Provider"
                question="Where does your workload run?"
                hint="The service that signs its ID tokens"
                summary={preset.value === 'custom' ? issuer : preset.label}
                state={stateOf(0)}
                onChange={changeTo(0)}
              >
                <FederationPolicyProviderTiles
                  selected={furthest > 0 ? preset.value : undefined}
                  onPick={onPickProvider}
                />
              </FederationPolicyStep>
              <FederationPolicyStep
                title="Workload"
                question="Which workload should Polar trust?"
                hint="A repository, IAM role or service account"
                summary={subject}
                state={stateOf(1)}
                onChange={changeTo(1)}
              >
                <Box flexDirection="column" gap="l">
                  {!preset.issuer && (
                    <FormField
                      control={control}
                      name="issuer"
                      rules={{
                        required: 'Enter the issuer URL',
                        pattern: {
                          value: /^https:\/\/\S+$/,
                          message: 'Enter a URL that starts with https://',
                        },
                      }}
                      render={({ field }) => (
                        <FormItem>
                          <FormLabel>Issuer URL</FormLabel>
                          <FormControl>
                            <Input
                              {...field}
                              placeholder={preset.issuerPlaceholder}
                              autoComplete="off"
                              spellCheck={false}
                            />
                          </FormControl>
                          <FormDescription>
                            {preset.issuerDescription}
                          </FormDescription>
                          <FormMessage />
                        </FormItem>
                      )}
                    />
                  )}
                  <FormField
                    control={control}
                    name="subject"
                    rules={{ required: 'Enter the workload to trust' }}
                    render={({ field }) => (
                      <FormItem>
                        <FederationPolicySubjectInput
                          key={preset.value}
                          preset={preset}
                          value={field.value}
                          onChange={field.onChange}
                        />
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                  <FormField
                    control={control}
                    name="audience"
                    rules={{ required: 'Enter an audience' }}
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>Audience</FormLabel>
                        <FormControl>
                          <Input {...field} autoComplete="off" />
                        </FormControl>
                        <FormDescription>
                          Request your ID tokens for this audience.
                        </FormDescription>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                  <Box>
                    <Button type="button" onClick={onContinue}>
                      Continue
                    </Button>
                  </Box>
                </Box>
              </FederationPolicyStep>
              <FederationPolicyStep
                title="Scopes"
                question="What can it access?"
                hint="The most its access tokens can do"
                summary={scopes.join(', ')}
                state={stateOf(2)}
                onChange={changeTo(2)}
                last
              >
                <Box flexDirection="column" gap="l">
                  <FormField
                    control={control}
                    name="scopes"
                    rules={{
                      validate: (value) =>
                        value.length > 0 || 'Select at least one scope',
                    }}
                    render={({ field }) => (
                      <FormItem>
                        <ScopePicker
                          options={enums.availableScopeValues}
                          value={field.value}
                          onChange={field.onChange}
                        />
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                  <Box justifyContent="end">
                    <Button type="submit" loading={mutation.isPending}>
                      {policy ? 'Save changes' : 'Add policy'}
                    </Button>
                  </Box>
                </Box>
              </FederationPolicyStep>
            </Box>
          </form>
        </Form>
        {created && (
          <Box flexDirection="column" gap="l">
            <FederationPolicySnippet
              preset={preset}
              policy={created}
              organizationId={organization.id}
            />
            <Box>
              <Button onClick={hide}>Done</Button>
            </Box>
          </Box>
        )}
      </Box>
    </>
  )
}
