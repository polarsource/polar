import { Contents } from '@/components/FieldGuide/Contents'
import { StreamVideo } from '@/components/Shared/StreamVideo'
import { Button } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
import Link from 'next/link'
import { Heading, Section } from './kit'

const FILM_VIDEO_ID = 'dd150505f55955403f2e2dd190771af7'

/** Early access to what we are building next: the announcement, the field guide's contents, then the film. */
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
    <Contents linked />
    <Box
      display="block"
      width="100%"
      aspectRatio="16 / 9"
      borderRadius="m"
      overflow="hidden"
    >
      <StreamVideo videoId={FILM_VIDEO_ID} />
    </Box>
  </Section>
)
