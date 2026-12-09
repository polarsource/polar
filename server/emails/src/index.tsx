import { render } from 'react-email'
import { Command } from 'commander'

import emails from './emails'

const readStdin = async (): Promise<string> => {
  const chunks: Buffer[] = []
  for await (const chunk of process.stdin) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk))
  }
  return Buffer.concat(chunks).toString('utf-8')
}

const program = new Command()

program
  .argument('<template>', 'name of the email template')
  .argument(
    '[props]',
    'props to pass to the email template, as a JSON string. Read from stdin when omitted: argv is capped by the OS (~128 KB per argument on Linux), which large props can exceed',
  )
  .action(async (template: string, props: string | undefined) => {
    try {
      const propsJson = props ?? (await readStdin())
      const parsedProps = JSON.parse(propsJson)
      // Emails queued before display_name was added carry the original organization name.
      if (parsedProps.organization) {
        parsedProps.organization.display_name ??= parsedProps.organization.name
      }
      const TemplateComponent = emails[template]
      if (!TemplateComponent) {
        console.error(`Template ${template} not found`)
        process.exit(1)
      }
      const Component = TemplateComponent as React.FC<Record<string, unknown>>
      const html = await render(<Component {...parsedProps} />)
      console.log(html)
    } catch (error) {
      console.error('Error rendering email template:', error)
      process.exit(1)
    }
  })

program.parseAsync(process.argv)
