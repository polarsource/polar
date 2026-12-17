import { StaticImage } from '@/components/Image/StaticImage'

const SOURCE = '/assets/landing/gradients'

/** Soft folds of light under a fine grain, filling the positioned element it is put in. */
export const Light = ({ name, sizes }: { name: string; sizes: string }) => (
  <span
    aria-hidden
    className="absolute inset-0 overflow-hidden rounded-[inherit]"
  >
    <StaticImage
      src={`${SOURCE}/${name}.webp`}
      alt=""
      fill
      sizes={sizes}
      className="object-cover"
    />
    <span
      className="absolute inset-0"
      style={{
        backgroundImage: `url(${SOURCE}/grain.webp)`,
        backgroundSize: 160,
      }}
    />
  </span>
)
