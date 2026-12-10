'use client'

import { schemas } from '@polar-sh/client'
import { useRef, useState } from 'react'
import { Accept, FileRejection, useDropzone } from 'react-dropzone'
import { FileRead, Upload } from './Upload'

export type FileObject<
  T extends FileRead | schemas['FileUpload'] = FileRead | schemas['FileUpload'],
> = T & {
  isProcessing: boolean
  isUploading: boolean
  uploadedBytes: number
  file?: File
}

const buildFileObject = <T extends FileRead | schemas['FileUpload']>(
  file: T,
): FileObject<T> => {
  return {
    ...file,
    isProcessing: false,
    isUploading: false,
    uploadedBytes: file.is_uploaded ? file.size : 0,
  }
}

const buildFileObjects = <T extends FileRead | schemas['FileUpload']>(
  files: T[],
): FileObject<T>[] => {
  return files.map((file) => buildFileObject(file))
}

interface FileUploadProps<T extends FileRead | schemas['FileUpload']> {
  service: schemas['FileServiceTypes']
  accept?: Accept
  maxSize?: number
  multiple?: boolean
  organization: schemas['Organization']
  initialFiles: FileRead[]
  onFilesUpdated: (files: FileObject<T>[]) => void
  onFilesRejected?: (rejections: FileRejection[]) => void
  onFileUploadError?: (fileName: string, error: Error) => void
  disabled?: boolean
}

export const useFileUpload = <T extends FileRead | schemas['FileUpload']>({
  service,
  accept,
  maxSize,
  multiple = true,
  organization,
  onFilesUpdated,
  onFilesRejected,
  onFileUploadError,
  initialFiles = [],
  disabled = false,
}: FileUploadProps<T>) => {
  const [files, setFilesState] = useState<FileObject<T>[]>(
    () => buildFileObjects(initialFiles) as unknown as FileObject<T>[],
  )

  const filesRef = useRef(files)

  const setFiles = (callback: (prev: FileObject<T>[]) => FileObject<T>[]) => {
    const updated = callback(filesRef.current)
    filesRef.current = updated
    setFilesState(updated)
    if (onFilesUpdated) {
      onFilesUpdated(updated)
    }
  }

  const updateFile = (
    fileId: string,
    callback: (prev: FileObject<T>) => FileObject<T>,
  ) => {
    setFiles((prev) => {
      return prev.map((f) => {
        if (f.id !== fileId) {
          return f
        }
        return callback(f)
      })
    })
  }

  const removeFile = (fileId: string) => {
    setFiles((prev) => {
      return prev.filter((file) => file.id !== fileId)
    })
  }

  const onFileCreate = (tempId: string, response: schemas['FileUpload']) => {
    setFiles((prev) => {
      const updated = prev.filter((f) => f.id !== tempId)
      const newFile = buildFileObject(response)
      newFile.isUploading = true
      return [...updated, newFile as unknown as FileObject<T>]
    })
  }

  const onFileProcessing = (tempId: string, file: File) => {
    const processingFile = {
      ...buildFileObject({
        id: tempId,
        name: file.name,
        size: file.size,
        mime_type: file.type || 'application/octet-stream',
        is_uploaded: false,
      } as unknown as T),
      isProcessing: true,
    }
    setFiles((prev) => [...prev, processingFile])
  }

  const onFileUploaded = (response: FileRead) => {
    updateFile(response.id, (prev) => {
      return {
        ...prev,
        ...response,
        isProcessing: false,
        isUploading: false,
        uploadedBytes: response.size,
      }
    })
  }

  const onFileUploadProgress = (
    file: schemas['FileUpload'],
    uploaded: number,
  ) => {
    updateFile(file.id, (prev) => {
      return {
        ...prev,
        uploadedBytes: uploaded,
      }
    })
  }

  const onFileError = (fileId: string, error: Error) => {
    removeFile(fileId)
    if (onFileUploadError) {
      const file = files.find((f) => f.id === fileId)
      onFileUploadError(file?.name ?? 'Unknown file', error)
    }
  }

  const onDrop = (acceptedFiles: File[], fileRejections: FileRejection[]) => {
    for (const file of acceptedFiles) {
      const upload = new Upload({
        service,
        organization,
        file,
        onFileProcessing,
        onFileCreate,
        onFileUploadProgress,
        onFileUploaded,
        onFileUploadError: onFileError,
      })
      upload.run()
    }

    if (onFilesRejected) {
      onFilesRejected(fileRejections)
    }
  }

  const dropzone = useDropzone({
    maxSize,
    multiple,
    accept,
    onDrop,
    disabled,
  })

  return {
    ...dropzone,
    files,
    setFiles,
    updateFile,
    removeFile,
  }
}
