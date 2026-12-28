const WHOLE =
  'h2, h3, h4, h5, h6, p, a, button, img, svg, canvas, figure, pre, table'

const MOST = 32
/** When the first block sets off, once the page is well on its way up. */
const START = 260
const STAGGER = 55
/** How far the first block travels, what each one after it adds, and the furthest any goes. */
const NEAREST = 70
const FURTHER = 22
const FURTHEST = 320

const isPainted = ({ backgroundColor, borderTopWidth }: CSSStyleDeclaration) =>
  (backgroundColor !== 'rgba(0, 0, 0, 0)' &&
    backgroundColor !== 'transparent') ||
  borderTopWidth !== '0px'

/** The pieces of a page that move as one: a line of the headline, a paragraph, a button, a card. */
const blocksOf = (element: Element): Element[] => {
  const { top, bottom, width, height } = element.getBoundingClientRect()
  if (!width || !height || bottom <= 0 || top >= window.innerHeight) return []

  const children = [...element.children]
  const isWhole =
    !children.length ||
    element.matches(WHOLE) ||
    (isPainted(getComputedStyle(element)) && height < window.innerHeight * 1.5)
  // Text inline with its siblings cannot move on its own, so its parent does.
  const hasInline = children.some(
    (child) => getComputedStyle(child).display === 'inline',
  )
  return isWhole || hasInline ? [element] : children.flatMap(blocksOf)
}

/** A steady but uneven number from 0 to 1 for each block, so no two move quite alike. */
const wobble = (index: number) => {
  const value = Math.sin(index * 12.9898 + 4.1) * 43758.5453
  return value - Math.floor(value)
}

/** Lifts what is on screen into place from below, top to bottom, each block a little later and from a little further than the last. */
export const riseIn = (page: Element) => {
  blocksOf(page)
    .map((element) => ({ element, rect: element.getBoundingClientRect() }))
    .sort((a, b) => a.rect.top - b.rect.top || a.rect.left - b.rect.left)
    .slice(0, MOST)
    .forEach(({ element }, index) => {
      const distance =
        Math.min(NEAREST + index * FURTHER, FURTHEST) + wobble(index) * 24
      element.animate(
        { translate: [`0 ${distance}px`, '0 0'] },
        {
          delay: START + index * STAGGER + wobble(index + 50) * 40,
          duration: 1000 + wobble(index + 100) * 300,
          easing: 'cubic-bezier(0.16, 1, 0.3, 1)',
          fill: 'backwards',
        },
      )
    })
}
