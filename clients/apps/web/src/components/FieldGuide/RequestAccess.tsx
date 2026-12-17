'use client'

/**
 * The manual's way in: a bracketed mono command that inverts to a solid ink block on hover, and takes the reader down
 * to the early access form at the end of the book.
 */
export function RequestAccess() {
  return (
    <a
      href="#early-access"
      onClick={(e) => {
        e.preventDefault()
        document
          .getElementById('early-access')
          ?.scrollIntoView({ block: 'start', behavior: 'smooth' })
      }}
      className="group px-1 py-1 font-mono text-[13px] leading-none whitespace-pre text-[#141414] no-underline transition-colors hover:bg-[#141414] hover:text-[#ffffff]"
    >
      <span className="text-[#707070] transition-colors group-hover:text-[#ffffff]">
        [
      </span>{' '}
      Request early access{' '}
      <span className="text-[#707070] transition-colors group-hover:text-[#ffffff]">
        ]
      </span>
    </a>
  )
}
