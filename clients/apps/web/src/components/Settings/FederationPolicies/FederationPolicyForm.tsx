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
import { Input } from '@polar-sh/orbit'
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
import { getFederationPolicyPreset } from './federationPolicyPresets'
import { FederationPolicyCreated } from './FederationPolicyCreated'
import {
  FederationPolicyMemberSelect,
  useFederationPolicySubjectLabel,
} from './FederationPolicyMemberSelect'
import { FederationPolicyProviderFields } from './FederationPolicyProviders'
import { FederationPolicyScopePicker } from './FederationPolicyScopePicker'
import { ALL_SCOPES } from './federationPolicyScopes'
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

  const isCLI = preset.value === 'cli'
  const form = useForm<FederationPolicyFormValues>({
    defaultValues: {
      issuer: policy?.issuer ?? preset.issuer ?? '',
      subject: policy?.subject ?? '',
      audience: isCLI ? CONFIG.BASE_URL : (policy?.audience ?? ''),
      scopes: ALL_SCOPES.filter((scope) => policy?.scopes.includes(scope)),
    },
  })
  const {
    control,
    handleSubmit,
    setError,
    clearErrors,
    trigger,
    getFieldState,
  } = form
  const [issuer, subject, scopes] = useWatch({
    control,
    name: ['issuer', 'subject', 'scopes'],
  })

  const subjectLabel = useFederationPolicySubjectLabel(
    organization.id,
    preset,
    subject,
  )

  const createPolicy = useCreateFederationPolicy(organization.id)
  const updatePolicy = useUpdateFederationPolicy(
    organization.id,
    policy?.id ?? '',
  )
  const mutation = policy ? updatePolicy : createPolicy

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
      if ('error' in error && error.error === 'FederationPolicyAlreadyExists') {
        setError('subject', {
          message:
            'Another policy already trusts this workload with this audience',
        })
        setCurrent(1)
        return
      }
      if (Array.isArray(error.detail)) {
        if (
          error.detail.some(
            ({ loc }) => loc[1] === 'scopes' && loc[2] !== undefined,
          )
        ) {
          setError('scopes', {
            message:
              "Some of these scopes aren't available. Reload the page and try again.",
          })
          return
        }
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
        subjectLabel={subjectLabel}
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
              <FederationPolicyProviderFields
                preset={preset}
                onChange={setPreset}
              />
              <FederationPolicyStepAction>Continue</FederationPolicyStepAction>
            </Box>
          </FederationPolicyStep>
          <FederationPolicyStep
            number={2}
            title="Workload"
            question={
              isCLI
                ? 'Whose CLI login should Polar trust?'
                : 'Which workload should Polar trust?'
            }
            hint="The identity your provider assigns to your workload"
            summary={subjectLabel}
            state={stateOf(1)}
            onChange={changeTo(1)}
          >
            <Box flexDirection="column" gap="l">
              <FormField
                control={control}
                name="subject"
                rules={{
                  required: isCLI
                    ? 'Select a user or enter a user ID'
                    : 'Enter the workload to trust',
                  pattern: preset.subjectPattern && {
                    value: preset.subjectPattern,
                    message:
                      preset.subjectPatternMessage ??
                      'Enter the workload to trust',
                  },
                }}
                render={({ field, fieldState }) => (
                  <FormItem>
                    {isCLI ? (
                      <>
                        <FederationPolicyMemberSelect
                          organizationId={organization.id}
                          preset={preset}
                          value={field.value}
                          onChange={(userId) => {
                            field.onChange(userId)
                            clearErrors('subject')
                          }}
                        />
                        <FormMessage />
                      </>
                    ) : (
                      <FederationPolicySubjectInput
                        key={preset.value}
                        preset={preset}
                        issuer={issuer}
                        value={field.value}
                        error={fieldState.error?.message}
                        onChange={(value) => {
                          field.onChange(value)
                          clearErrors('subject')
                        }}
                      />
                    )}
                  </FormItem>
                )}
              />
              <FormField
                control={control}
                name="audience"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Audience</FormLabel>
                    <FormControl>
                      <Input
                        {...field}
                        placeholder={CONFIG.BASE_URL}
                        readOnly={isCLI}
                        autoComplete="off"
                        spellCheck={false}
                      />
                    </FormControl>
                    <FormDescription>
                      {isCLI
                        ? 'The Polar CLI always uses the Polar API URL.'
                        : 'Request your ID tokens for this audience. Leave it empty to use the Polar API URL.'}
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
