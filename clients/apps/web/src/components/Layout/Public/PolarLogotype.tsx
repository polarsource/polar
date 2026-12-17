'use client'

import LogoIcon from '@/components/Brand/logos/LogoIcon'
import LogoType from '@/components/Brand/logos/LogoType'

import { useOutsideClick } from '@/utils/useOutsideClick'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@polar-sh/ui/components/ui/dropdown-menu'
import { ArrowDown, Clipboard } from '@polar-sh/orbit/icons'
import Link from 'next/link'
import { MouseEventHandler, useCallback, useRef, useState } from 'react'
import { twMerge } from 'tailwind-merge'

export const PolarLogotype = ({
  logoVariant = 'icon',
  size,
  className,
  logoClassName,
  href,
}: {
  logoVariant?: 'icon' | 'logotype'
  size?: number
  className?: string
  logoClassName?: string
  href?: string
}) => {
  const PolarLogotypeRef = useRef<HTMLDivElement>(null)

  const [PolarLogotypeOpen, setPolarLogotypeOpen] = useState(false)

  useOutsideClick([PolarLogotypeRef], () => setPolarLogotypeOpen(false))

  const handleTriggerClick: MouseEventHandler<HTMLElement> = useCallback(
    (e) => {
      e.preventDefault()
      e.stopPropagation()
      setPolarLogotypeOpen(true)
    },
    [],
  )

  const handleCopyLogoToClipboard = useCallback(() => {
    navigator.clipboard.writeText(
      logoVariant === 'icon' ? PolarIconSVGString : PolarLogoSVGString,
    )
    setPolarLogotypeOpen(false)
  }, [logoVariant])

  const LogoComponent =
    logoVariant === 'logotype' ? (
      <LogoType
        className={twMerge(
          '-ml-2 text-black md:ml-0 dark:text-white',
          logoClassName,
        )}
        width={size ?? 111}
      />
    ) : (
      <LogoIcon
        className={twMerge('text-black dark:text-white', logoClassName)}
        size={size ?? 42}
      />
    )

  return (
    <div className={twMerge('relative flex flex-row items-center', className)}>
      <DropdownMenu open={PolarLogotypeOpen}>
        <DropdownMenuTrigger
          className={href ? 'cursor-pointer' : ''}
          onContextMenu={handleTriggerClick}
        >
          {href ? (
            <Link href={href} aria-label="Polar">
              {LogoComponent}
            </Link>
          ) : (
            <div>{LogoComponent}</div>
          )}
        </DropdownMenuTrigger>
        <DropdownMenuContent ref={PolarLogotypeRef} align="start">
          <DropdownMenuItem
            className="flex flex-row gap-x-3"
            onClick={handleCopyLogoToClipboard}
          >
            <Clipboard className="h-3 w-3" />
            <span>Copy Logo as SVG</span>
          </DropdownMenuItem>
          <DropdownMenuItem
            className="flex flex-row gap-x-3"
            onClick={() => setPolarLogotypeOpen(false)}
          >
            <ArrowDown className="h-3 w-3" />
            <Link href="/assets/brand/polar_brand.zip">
              Download Branding Assets
            </Link>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}

const PolarIconSVGString = `<svg width="310" height="310" viewBox="0 0 310 310" fill="none" xmlns="http://www.w3.org/2000/svg"><path d="M137.95 113.838L58.12 34.007C49.22 41.134 41.134 49.22 34.007 58.12L113.838 137.95L0.941 137.95C-0.314 149.282 -0.314 160.718 0.941 172.05L113.838 172.05L34.007 251.88C41.134 260.78 49.22 268.866 58.12 275.993L137.95 196.162L137.95 309.059C149.282 310.314 160.718 310.314 172.05 309.059L172.05 0.941C160.718 -0.314 149.282 -0.314 137.95 0.941Z" fill="white"/><path d="M259.878 40.87C238.754 60.282 223.431 85.176 215.617 112.78C207.802 140.384 207.802 169.616 215.617 197.22C223.431 224.824 238.754 249.718 259.878 269.13C268.277 261.412 275.798 252.791 282.305 243.423C266.084 228.298 254.337 209.003 248.348 187.649C242.359 166.295 242.359 143.705 248.348 122.351C254.337 100.997 266.084 81.702 282.305 66.577C275.798 57.209 268.277 48.588 259.878 40.87Z" fill="white"/></svg>`

const PolarLogoSVGString = `<svg viewBox="0 0 1215 384" fill="none" xmlns="http://www.w3.org/2000/svg"><path d="M433.79 60.64H538.14C563.86 60.64 584.44 66.89 599.87 79.38C615.55 91.63 623.39 110.86 623.39 137.07C623.39 163.28 615.55 182.63 599.87 195.12C584.44 207.37 563.86 213.49 538.14 213.49H466.86V323.36H433.79V60.64ZM540.35 184.1C556.76 184.1 568.89 180.3 576.72 172.71C584.81 164.87 588.85 152.99 588.85 137.07C588.85 121.15 584.81 109.39 576.72 101.8C568.89 93.96 556.76 90.04 540.35 90.04H466.86V184.1H540.35ZM725.14 328.87C706.27 328.87 689.86 324.7 675.9 316.37C662.18 308.05 651.65 296.41 644.3 281.47C636.95 266.28 633.28 249.01 633.28 229.66C633.28 210.31 636.95 193.16 644.3 178.22C651.65 163.03 662.18 151.28 675.9 142.95C689.86 134.62 706.27 130.46 725.14 130.46C743.75 130.46 759.92 134.62 773.63 142.95C787.6 151.28 798.25 163.03 805.6 178.22C812.95 193.16 816.62 210.31 816.62 229.66C816.62 249.01 812.95 266.28 805.6 281.47C798.25 296.41 787.6 308.05 773.63 316.37C759.92 324.7 743.75 328.87 725.14 328.87ZM725.14 303.15C738.61 303.15 749.87 299.96 758.94 293.59C768 286.98 774.74 278.16 779.15 267.14C783.56 255.87 785.76 243.38 785.76 229.66C785.76 215.94 783.56 203.57 779.15 192.55C774.74 181.28 768 172.47 758.94 166.1C749.87 159.48 738.61 156.18 725.14 156.18C711.66 156.18 700.27 159.48 690.96 166.1C681.9 172.47 675.16 181.28 670.76 192.55C666.35 203.57 664.14 215.94 664.14 229.66C664.14 243.38 666.35 255.87 670.76 267.14C675.16 278.16 681.9 286.98 690.96 293.59C700.27 299.96 711.66 303.15 725.14 303.15ZM848.81 60.64H878.2V323.36H848.81V60.64ZM972 328.5C953.14 328.5 938.08 323.6 926.81 313.8C915.79 304.01 910.28 291.15 910.28 275.22C910.28 261.5 913.46 250.48 919.83 242.15C926.2 233.83 935.02 227.46 946.28 223.05C957.55 218.64 972.25 214.84 990.38 211.66C994.54 210.92 998.58 210.19 1002.5 209.45C1010.83 207.74 1017.44 205.9 1022.34 203.94C1027.24 201.98 1030.92 199.41 1033.36 196.23C1035.81 193.04 1037.04 188.88 1037.04 183.73C1037.04 175.4 1034.1 168.79 1028.22 163.89C1022.34 158.75 1012.3 156.18 998.09 156.18C986.33 156.18 977.03 157.4 970.17 159.85C963.55 162.3 958.78 166.34 955.84 171.98C952.9 177.36 951.06 184.71 950.33 194.02H919.46C920.44 174.67 927.42 159.24 940.4 147.72C953.39 136.21 972.98 130.46 999.19 130.46C1018.79 130.46 1034.71 135.23 1046.96 144.79C1059.45 154.34 1065.7 169.77 1065.7 191.08V281.1C1065.7 288.69 1066.43 294.33 1067.9 298C1069.37 301.43 1071.82 303.15 1075.25 303.15C1076.72 302.9 1078.19 302.78 1079.66 302.78V323.36C1074.27 324.58 1069.5 325.19 1065.33 325.19C1059.7 325.19 1054.92 324.34 1051 322.62C1047.08 320.91 1043.9 317.97 1041.45 313.8C1039.24 309.39 1037.9 303.39 1037.41 295.8H1036.67C1030.3 306.33 1021.73 314.41 1010.95 320.05C1000.17 325.68 987.19 328.5 972 328.5ZM974.94 302.78C986.95 302.78 997.6 300.94 1006.91 297.27C1016.46 293.59 1023.81 287.84 1028.96 280C1034.34 272.16 1037.04 262.49 1037.04 250.97V221.21C1034.59 223.91 1029.45 226.48 1021.61 228.93C1014.01 231.38 1004.46 233.7 992.95 235.91C980.21 238.36 970.17 241.17 962.82 244.36C955.47 247.54 949.96 251.46 946.28 256.12C942.85 260.77 941.14 266.65 941.14 273.75C941.14 283.31 943.83 290.53 949.22 295.43C954.61 300.33 963.19 302.78 974.94 302.78ZM1119.54 173.08H1141.59C1146.99 159.61 1153.71 149.19 1161.8 141.85C1170.13 134.5 1180.66 130.82 1193.4 130.82C1199.77 130.82 1205.52 131.19 1210.67 131.93V161.32C1206.26 160.58 1202.22 160.22 1198.54 160.22C1187.28 160.22 1177.23 163.03 1168.41 168.67C1159.59 174.06 1152.74 181.53 1147.84 191.08C1143.19 200.63 1140.85 211.41 1140.85 223.42L1119.54 173.08ZM1111.46 135.97H1140.85V323.36H1111.46V135.97Z" fill="white"/><path d="M137.95 150.838L58.12 71.007C49.22 78.134 41.134 86.22 34.007 95.12L113.838 174.95L0.941 174.95C-0.314 186.282 -0.314 197.718 0.941 209.05L113.838 209.05L34.007 288.88C41.134 297.78 49.22 305.866 58.12 312.993L137.95 233.162L137.95 346.059C149.282 347.314 160.718 347.314 172.05 346.059L172.05 37.941C160.718 36.686 149.282 36.686 137.95 37.941Z" fill="white"/><path d="M259.878 77.87C238.754 97.282 223.431 122.176 215.617 149.78C207.802 177.384 207.802 206.616 215.617 234.22C223.431 261.824 238.754 286.718 259.878 306.13C268.277 298.412 275.798 289.791 282.305 280.423C266.084 265.298 254.337 246.003 248.348 224.649C242.359 203.295 242.359 180.705 248.348 159.351C254.337 137.997 266.084 118.702 282.305 103.577C275.798 94.209 268.277 85.588 259.878 77.87Z" fill="white"/></svg>`
