import { useCreateCustomField } from '@/hooks/queries'
import { apiErrorToast, setValidationErrors } from '@/utils/api/errors'
import { stripEmptyProperties } from '@/utils/object'
import { isValidationError, schemas } from '@polar-sh/client'
import { Button, InlineModalHeader } from '@polar-sh/orbit'
import { Form } from '@polar-sh/ui/components/ui/form'
import { useCallback } from 'react'
import { SubmitHandler, useForm, useFormState } from 'react-hook-form'
import { toast } from '../Toast/use-toast'
import CustomFieldForm from './CustomFieldForm'

interface CreateCustomFieldModalContentProps {
  organization: schemas['Organization']
  onCustomFieldCreated: (customField: schemas['CustomField']) => void
  hideModal: () => void
}

const CreateCustomFieldModalContent = ({
  organization,
  onCustomFieldCreated,
  hideModal,
}: CreateCustomFieldModalContentProps) => {
  const createCustomField = useCreateCustomField(organization.id)

  const form = useForm<schemas['CustomFieldCreate']>({
    defaultValues: {
      organization_id: organization.id,
      type: 'text',
      properties: {},
    },
  })

  const { control, handleSubmit, setError } = form
  const { errors } = useFormState({ control })

  const onSubmit: SubmitHandler<schemas['CustomFieldCreate']> = useCallback(
    async (customFieldCreate) => {
      const { data: customField, error } = await createCustomField.mutateAsync({
        ...customFieldCreate,
        properties: stripEmptyProperties(customFieldCreate.properties),
      } as schemas['CustomFieldCreate'])
      if (error) {
        if (isValidationError(error.detail)) {
          setValidationErrors(error.detail, setError, 1, [
            'text',
            'number',
            'date',
            'checkbox',
            'select',
          ])
        } else {
          apiErrorToast(error, toast)
        }
        return
      }
      toast({
        title: 'Custom Field Created',
        description: `Custom field ${customField.name} was created successfully`,
      })
      onCustomFieldCreated(customField)
    },
    [createCustomField, onCustomFieldCreated, setError],
  )

  return (
    <div className="flex flex-col overflow-y-auto">
      <InlineModalHeader className="pb-2" hide={hideModal}>
        <h2 className="text-lg">Create Custom Field</h2>
      </InlineModalHeader>
      <div className="flex flex-col gap-y-6 px-8 pb-10">
        <p className="dark:text-polar-500 text-sm text-gray-500">
          Custom Fields allow you to ask additional information from your
          customers at checkout, and will be available for use in all products
          of your organization.
        </p>
        <div className="flex flex-col gap-y-6">
          <Form {...form}>
            <form
              className="flex flex-col gap-y-6"
              onSubmit={handleSubmit(onSubmit)}
            >
              <CustomFieldForm update={false} />
              {errors.root && (
                <p className="text-destructive-foreground text-sm">
                  {errors.root.message}
                </p>
              )}
              <div className="mt-4 flex flex-row items-center gap-x-4">
                <Button
                  className="self-start"
                  type="submit"
                  loading={createCustomField.isPending}
                  disabled={createCustomField.isPending}
                >
                  Create
                </Button>
                <Button
                  variant="ghost"
                  className="self-start"
                  onClick={hideModal}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </Form>
        </div>
      </div>
    </div>
  )
}

export default CreateCustomFieldModalContent
