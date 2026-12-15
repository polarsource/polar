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
import { CONFIG } from '@/utils/config'
import { schemas } from '@polar-sh/client'
import { Input, Text } from '@polar-sh/orbit'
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
import {
  FederationPolicyPreset,
  getFederationPolicyPreset,
} from './federationPolicyPresets'
import { FederationPolicyCreated } from './FederationPolicyCreated'
import { FederationPolicyProviderCards } from './FederationPolicyProviders'
import { FederationPolicyScopePicker } from './FederationPolicyScopePicker'
import {
  FederationPolicyStep,
  FederationPolicyStepAction,
  FederationPolicyStepState,
} from './FederationPolicyStep'
import { FederationPolicySubjectInput } from './FederationPolicySubjectInput'

type FederationPolicyFormValues = schemas['FederationPolicyCreate']

const STEP_FIELDS = [['issuer'], ['subject', 'audience']] as const

export const FederationPolicyForm = ({
  organization,
  policy,
  onDone,
}: {
  organization: schemas['Organization']
  policy?: schemas['FederationPolicy']
  onDone: () => void
}) => {
  const [preset, setPreset] = useState(() =>
    getFederationPolicyPreset(
      policy?.issuer ?? 'https://token.actions.githubusercontent.com',
    ),
  )
  const [current, setCurrent] = useState(policy ? 1 : 0)
  const [created, setCreated] = useState<schemas['FederationPolicy']>()

  const form = useForm<FederationPolicyFormValues>({
    defaultValues: {
      issuer: policy?.issuer ?? preset.issuer ?? '',
      subject: policy?.subject ?? '',
      audience: policy?.audience ?? '',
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

  const onPickProvider = (next: FederationPolicyPreset) => {
    if (next.value === preset.value) return
    setPreset(next)
    setValue('issuer', next.issuer ?? '')
    setValue('subject', '')
  }

  const onContinue = async () => {
    if (await trigger([...STEP_FIELDS[current]])) setCurrent(current + 1)
  }

  const onSubmit = async (values: FederationPolicyFormValues) => {
    const { data, error } = await mutation.mutateAsync({
      ...values,
      audience: values.audience || CONFIG.BASE_URL,
    })
    if (error) {
      if (isSessionNotFreshError(error)) return
      if (Array.isArray(error.detail)) {
        setValidationErrors(error.detail, setError)
        const invalidStep = STEP_FIELDS.findIndex((fields) =>
          fields.some((field) => getFieldState(field).invalid),
        )
        if (invalidStep !== -1) setCurrent(invalidStep)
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
    if (policy) onDone()
    else setCreated(data)
  }

  if (created) {
    return (
      <FederationPolicyCreated
        preset={preset}
        policy={created}
        organizationId={organization.id}
        onDone={onDone}
      />
    )
  }

  const stateOf = (step: number): FederationPolicyStepState =>
    step < current ? 'done' : step === current ? 'current' : 'upcoming'
  const changeTo = (step: number) => () => setCurrent(step)

  return (
    <Form {...form}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          if (current === STEP_FIELDS.length) handleSubmit(onSubmit)()
          else onContinue()
        }}
      >
        <Box as="ol" flexDirection="column">
          <FederationPolicyStep
            number={1}
            title="Provider"
            question="Where does your workload get its identity?"
            hint="Who signs your workload's ID tokens"
            summary={preset.value === 'custom' ? issuer : preset.label}
            state={stateOf(0)}
            onChange={changeTo(0)}
          >
            <Box flexDirection="column" gap="l">
              <FederationPolicyProviderCards
                selected={preset.value}
                onPick={onPickProvider}
              />
              <Text color="muted">{preset.explainer}</Text>
              {preset.issuer ? (
                <Box flexDirection="column" gap="xs">
                  <Text
                    as="label"
                    variant="title"
                    htmlFor="federation-policy-issuer"
                  >
                    Issuer URL
                  </Text>
                  <Input
                    id="federation-policy-issuer"
                    value={preset.issuer}
                    readOnly
                    className="font-mono"
                  />
                </Box>
              ) : (
                <FormField
                  control={control}
                  name="issuer"
                  rules={{
                    required: 'Enter the issuer URL',
                    pattern: preset.issuerPattern
                      ? {
                          value: preset.issuerPattern,
                          message:
                            preset.issuerPatternMessage ??
                            'Enter the issuer URL',
                        }
                      : {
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
              <FederationPolicyStepAction>Continue</FederationPolicyStepAction>
            </Box>
          </FederationPolicyStep>
          <FederationPolicyStep
            number={2}
            title="Workload"
            question="Which workload should Polar trust?"
            hint="A repository, IAM role or service account"
            summary={subject}
            state={stateOf(1)}
            onChange={changeTo(1)}
          >
            <Box flexDirection="column" gap="l">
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
                rules={{
                  required: preset.audience
                    ? 'Enter the Application (client) ID'
                    : false,
                }}
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Audience</FormLabel>
                    <FormControl>
                      <Input
                        {...field}
                        placeholder={
                          preset.audience?.placeholder ?? CONFIG.BASE_URL
                        }
                        autoComplete="off"
                        spellCheck={false}
                      />
                    </FormControl>
                    <FormDescription>
                      {preset.audience?.description ??
                        'Request your ID tokens for this audience. Leave it empty to use the Polar API URL.'}
                    </FormDescription>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <FederationPolicyStepAction>Continue</FederationPolicyStepAction>
            </Box>
          </FederationPolicyStep>
          <FederationPolicyStep
            number={3}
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
                    <FederationPolicyScopePicker
                      value={field.value}
                      onChange={field.onChange}
                    />
                    <FormMessage />
                  </FormItem>
                )}
              />
              <FederationPolicyStepAction loading={mutation.isPending}>
                {policy ? 'Save changes' : 'Add policy'}
              </FederationPolicyStepAction>
            </Box>
          </FederationPolicyStep>
        </Box>
      </form>
    </Form>
  )
}
