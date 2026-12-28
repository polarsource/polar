import { AddPhotoAlternateOutlined } from '@polar-sh/orbit/icons'
import { schemas } from '@polar-sh/client'
import { Avatar, Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import { FormField, FormMessage } from '@polar-sh/ui/components/ui/form'
import { useCallback } from 'react'
import { FileRejection } from 'react-dropzone'
import { useFormContext, useWatch } from 'react-hook-form'
import { twMerge } from 'tailwind-merge'
import { FileObject, useFileUpload } from '../FileUpload'
import { useModal } from '../Modal/useModal'
import { ClickToCopy } from '../Shared/ClickToCopy'
import { ChangeOrganizationNameModal } from './ChangeOrganizationNameModal'

export const OrganizationIdentityRow = ({
  organization,
  readOnly,
}: {
  organization: schemas['Organization']
  readOnly: boolean
}) => {
  const { control, setError, setValue } =
    useFormContext<schemas['OrganizationUpdate']>()
  const avatarURL = useWatch({ control, name: 'avatar_url' })
  const { isShown, show, hide } = useModal()

  const onFilesUpdated = useCallback(
    (files: FileObject<schemas['OrganizationAvatarFileRead']>[]) => {
      if (files.length === 0) {
        return
      }
      const lastFile = files[files.length - 1]
      setValue('avatar_url', lastFile.public_url, { shouldDirty: true })
    },
    [setValue],
  )
  const onFilesRejected = useCallback(
    (rejections: FileRejection[]) => {
      rejections.forEach((rejection) => {
        setError('avatar_url', { message: rejection.errors[0].message })
      })
    },
    [setError],
  )
  const { getRootProps, getInputProps, isDragActive } = useFileUpload({
    organization: organization,
    service: 'organization_avatar',
    accept: {
      'image/jpeg': [],
      'image/png': [],
      'image/gif': [],
      'image/webp': [],
      'image/svg+xml': [],
    },
    maxSize: 1 * 1024 * 1024,
    onFilesUpdated,
    onFilesRejected,
    initialFiles: [],
    multiple: false,
    disabled: readOnly,
  })

  return (
    <>
      <FormField
        control={control}
        name="avatar_url"
        render={() => (
          <Box
            flexDirection="column"
            rowGap="s"
            paddingHorizontal="xl"
            paddingVertical="l"
          >
            <Box
              flexDirection={{ base: 'column', sm: 'row' }}
              alignItems={{ base: 'stretch', sm: 'center' }}
              columnGap="l"
              rowGap="l"
            >
              <Box alignItems="center" columnGap="l" flexGrow={1} minWidth={0}>
                <div
                  {...getRootProps()}
                  className={twMerge(
                    'relative shrink-0',
                    readOnly ? 'cursor-not-allowed' : 'cursor-pointer',
                    isDragActive && 'opacity-50',
                  )}
                >
                  <input {...getInputProps()} aria-label="Logo" />
                  <Avatar
                    avatar_url={avatarURL ?? ''}
                    name={organization.name ?? ''}
                    className={twMerge(
                      'h-12 w-12 transition-opacity',
                      !readOnly && 'hover:opacity-75',
                    )}
                  />
                  {!readOnly && (
                    <div className="absolute inset-0 flex items-center justify-center opacity-0 transition-opacity hover:opacity-100">
                      <AddPhotoAlternateOutlined className="dark:text-polar-400 text-gray-600" />
                    </div>
                  )}
                </div>

                <Box flexDirection="column" flexGrow={1} minWidth={0}>
                  <span className="truncate text-sm font-medium">
                    {organization.name}
                  </span>
                  <span className="dark:text-polar-500 truncate text-sm text-gray-500">
                    <ClickToCopy>{organization.slug}</ClickToCopy>
                  </span>
                </Box>
              </Box>

              {!readOnly && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={show}
                >
                  Change name & slug
                </Button>
              )}
            </Box>
            <FormMessage className="text-xs/snug" />
          </Box>
        )}
      />

      <ChangeOrganizationNameModal
        organization={organization}
        isShown={isShown}
        hide={hide}
      />
    </>
  )
}
