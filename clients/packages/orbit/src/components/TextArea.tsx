import { Textarea } from './ui/textarea'
import { twMerge } from 'tailwind-merge'

export interface TextAreaProps extends React.ComponentProps<'textarea'> {
  resizable?: boolean | undefined
}

const TextArea = ({
  ref,
  resizable = true,
  className,
  ...props
}: TextAreaProps) => {
  const classNames = twMerge(
    'dark:border-polar-700 bg-white shadow-xs dark:bg-polar-800 dark:text-white dark:placeholder:text-polar-500 min-h-[120px] rounded-2xl p-4 text-sm border-gray-200 outline-none focus:z-10 dark:ring-offset-transparent focus:border-gray-400 focus:ring-[3px] focus:ring-gray-400/20 focus-visible:ring-[3px] focus-visible:ring-gray-400/20 focus-visible:ring-offset-0 dark:focus:border-polar-500/70 dark:focus:ring-polar-500/20 dark:focus-visible:ring-polar-500/20',
    resizable ? '' : 'resize-none',
    className,
  )

  return <Textarea ref={ref} className={classNames} {...props} />
}

TextArea.displayName = 'TextArea'

export { TextArea }
