import { Text } from '@polar-sh/orbit'
import { PillLink, TitledGround } from './ground'
import { SetupGuide } from './SetupGuide'

/** How to get Polar into a project, from the terminal. */
export const Build = () => (
  <TitledGround
    id="build"
    title="Integrate from your terminal"
    body={
      <>
        <Text variant="body" as="p" color="inherit" wrap="pretty">
          Hand it to your agent, or run it yourself.
        </Text>
        <PillLink href="/integrate" label="Ways to integrate" />
      </>
    }
  >
    <SetupGuide />
  </TitledGround>
)
