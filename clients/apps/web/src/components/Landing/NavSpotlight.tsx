import { StaticImage } from '@/components/Image/StaticImage'
import { Text } from '@polar-sh/orbit'
import Link from 'next/link'
import { twMerge } from 'tailwind-merge'
import type { NavMenuSpotlight } from './desktopNavigation'
import { TeamPhotos } from './TeamPhotos'

const Picture = ({ picture }: Pick<NavMenuSpotlight, 'picture'>) => {
  if ('team' in picture) return <TeamPhotos sizes="40rem" />
  return (
    <StaticImage
      src={`/assets/landing/renders/${picture.render}.webp`}
      alt=""
      fill
      sizes="24rem"
      className="object-cover object-[50%_38%]"
    />
  )
}

/** The one page of a menu worth a picture: an object standing to the right, or the team across the whole card. */
export const NavSpotlight = ({
  spotlight: { name, body, href, picture },
  onFollow,
}: {
  spotlight: NavMenuSpotlight
  onFollow: () => void
}) => {
  const isPale = 'render' in picture

  return (
    <Link
      href={href}
      onClick={onFollow}
      className={twMerge(
        'group relative isolate flex min-h-44 grow flex-col justify-end overflow-hidden rounded-xl p-6 outline-offset-2 focus-visible:outline-2 focus-visible:outline-[#0a3cff]',
        isPale ? 'bg-[#d6d6d6] text-[#111112]' : 'text-white',
      )}
    >
      <span
        className={twMerge(
          'absolute inset-y-0 right-0 -z-10 transition-transform duration-700 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.03] motion-reduce:transition-none',
          isPale
            ? 'w-3/5 [mask-image:linear-gradient(to_right,transparent,#000_35%)]'
            : 'left-0',
        )}
      >
        <Picture picture={picture} />
      </span>
      <Text variant="body" as="span" color="inherit">
        {name}
      </Text>
      <span className={isPale ? 'text-[#6b6c6e]' : 'text-white/75'}>
        <Text variant="body" as="span" color="inherit">
          {body}
        </Text>
      </span>
    </Link>
  )
}
