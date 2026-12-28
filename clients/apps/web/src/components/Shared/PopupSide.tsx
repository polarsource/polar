'use client'

import { createContext, type ReactNode, useContext } from 'react'

export type PopupSide = 'left'

const PopupSideContext = createContext<PopupSide | null>(null)

// Where previews, menus and tooltips open inside an area, in place of their
// own side. A panel at the right edge of the screen opens them to the left,
// over the page, rather than down along its own narrow column.
export const PopupSideProvider = ({
  side,
  children,
}: {
  side: PopupSide
  children: ReactNode
}) => (
  <PopupSideContext.Provider value={side}>{children}</PopupSideContext.Provider>
)

export const usePopupSide = () => useContext(PopupSideContext)
