import { Contents } from '@/components/FieldGuide/Contents'
import { Button } from '@polar-sh/orbit'
import Link from 'next/link'
import { Heading, Section } from './kit'

/** Early access to what we are building next: the announcement, then the field guide's contents. */
export const Announcement = () => (
  <Section id="field-guide">
    <Heading
      center
      title="Agent-first billing, in early access"
      subtitle="A first look at our new usage engine"
      actions={
        <>
          <Link href="/field-guide" prefetch>
            <Button>Read the field guide</Button>
          </Link>
          <Link href="/field-guide#early-access">
            <Button variant="ghost">Request early access</Button>
          </Link>
        </>
      }
    />
    <Contents linked count={8} columns={4} />
  </Section>
)
