import { Ground } from './ground'
import { Light } from './Light'
import { Showcase } from './Showcase'

/** Where all of this is heading, and the way to the whole of it. */
export const Polestar = () => (
  <Ground id="polestar" ruled={false} className="py-0 md:py-0">
    <Showcase
      tone="dark"
      title="Our Polestar"
      statement={
        <>
          <span>A business that runs itself.</span>{' '}
          <span>
            <span>You set the direction.</span>
          </span>
        </>
      }
      link={{ href: '/polestar', label: 'Read the vision' }}
    >
      <Light name="polestar" sizes="100vw" />
    </Showcase>
  </Ground>
)
