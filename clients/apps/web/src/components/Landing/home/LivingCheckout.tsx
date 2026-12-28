'use client'

import { Text } from '@polar-sh/orbit'
import {
  Apple,
  Banknote,
  ChevronDown,
  CreditCard,
  Wallet,
} from '@polar-sh/orbit/icons'
import { useReducedMotion } from 'motion/react'
import { useEffect, useState, type ReactNode } from 'react'
import { twMerge } from 'tailwind-merge'
import { useInView } from '@/hooks/useInView'
import { DisplayTitle } from '../DisplayTitle'
import { Light } from './Light'

const ICONS = {
  bank: Banknote,
  card: CreditCard,
  apple: Apple,
  wallet: Wallet,
}

type Method = [name: string, icon: keyof typeof ICONS]

interface Words {
  email: string
  address: string
  business: string
  subtotal: string
  tax: string
  total: string
  pay: string
}

interface Market {
  /** As it is called in the row of countries. */
  name: string
  /** As the customer reads it. */
  country: string
  lang: string
  email: string
  price: string
  tax: string
  total: string
  methods: [Method, Method, Method]
  words: Words
}

const ENGLISH: Words = {
  email: 'Email',
  address: 'Billing address',
  business: 'I’m purchasing as a business',
  subtotal: 'Subtotal',
  tax: 'Taxes',
  total: 'Total',
  pay: 'Pay now',
}

/** One product, bought once. The words are the checkout's own translations, and tax is included in the price or added to it as each country is used to. */
const MARKETS: Market[] = [
  {
    name: 'United States',
    country: 'New York, United States',
    lang: 'en',
    email: 'maya@example.com',
    price: '$49.00',
    tax: '$4.35',
    total: '$53.35',
    methods: [
      ['Cash App Pay', 'wallet'],
      ['Card', 'card'],
      ['Apple Pay', 'apple'],
    ],
    words: ENGLISH,
  },
  {
    name: 'Sweden',
    country: 'Sverige',
    lang: 'sv',
    email: 'astrid@example.com',
    price: '499,00 kr',
    tax: '99,80 kr',
    total: '499,00 kr',
    methods: [
      ['Kort', 'card'],
      ['Apple Pay', 'apple'],
      ['Google Pay', 'wallet'],
    ],
    words: {
      email: 'Email',
      address: 'Faktureringsadress',
      business: 'Jag köper som företag',
      subtotal: 'Delsumma',
      tax: 'Moms (ingår)',
      total: 'Totalt',
      pay: 'Betala nu',
    },
  },
  {
    name: 'Netherlands',
    country: 'Nederland',
    lang: 'nl',
    email: 'sanne@example.com',
    price: '€ 49,00',
    tax: '€ 8,50',
    total: '€ 49,00',
    methods: [
      ['iDEAL', 'bank'],
      ['Kaart', 'card'],
      ['Apple Pay', 'apple'],
    ],
    words: {
      email: 'E-mailadres',
      address: 'Factuuradres',
      business: 'Ik koop als bedrijf',
      subtotal: 'Subtotaal',
      tax: 'Btw (inbegrepen)',
      total: 'Totaal',
      pay: 'Nu betalen',
    },
  },
  {
    name: 'South Korea',
    country: '대한민국',
    lang: 'ko',
    email: 'jiwoo@example.com',
    price: '₩68,000',
    tax: '₩6,182',
    total: '₩68,000',
    methods: [
      ['Kakao Pay', 'wallet'],
      ['Naver Pay', 'wallet'],
      ['카드', 'card'],
    ],
    words: {
      email: '이메일',
      address: '청구지 주소',
      business: '사업자로 구매합니다',
      subtotal: '소계',
      tax: '부가세 (포함)',
      total: '합계',
      pay: '지금 결제하기',
    },
  },
  {
    name: 'India',
    country: 'India',
    lang: 'en',
    email: 'priya@example.com',
    price: '₹4,200.00',
    tax: '₹756.00',
    total: '₹4,956.00',
    methods: [
      ['UPI', 'wallet'],
      ['Card', 'card'],
      ['Google Pay', 'wallet'],
    ],
    words: ENGLISH,
  },
  {
    name: 'France',
    country: 'France',
    lang: 'fr',
    email: 'camille@example.com',
    price: '49,00 €',
    tax: '8,17 €',
    total: '49,00 €',
    methods: [
      ['Carte', 'card'],
      ['Apple Pay', 'apple'],
      ['Google Pay', 'wallet'],
    ],
    words: {
      email: 'E-mail',
      address: 'Adresse de facturation',
      business: 'J’achète en tant qu’entreprise',
      subtotal: 'Sous-total',
      tax: 'TVA (incluse)',
      total: 'Total',
      pay: 'Payer maintenant',
    },
  },
]

const BEAT = 3600

/** A piece of the checkout, settling into place. Key it by what it says and it does so on every change. `order` sets how late, so a change runs down the card. */
const Swap = ({ order, children }: { order: number; children: ReactNode }) => (
  <span
    className="block animate-[rise_600ms_cubic-bezier(0.22,1,0.36,1)_both] whitespace-nowrap motion-reduce:animate-none"
    style={{ animationDelay: `${order * 45}ms` }}
  >
    {children}
  </span>
)

const Words = ({
  order,
  muted = false,
  children,
}: {
  order: number
  muted?: boolean
  children: string
}) => (
  <span className={muted ? 'text-[#6b6c6e]' : undefined}>
    <Swap key={children} order={order}>
      <Text variant="body" as="span" color="inherit">
        {children}
      </Text>
    </Swap>
  </span>
)

const Line = ({
  name,
  value,
  order,
  muted = false,
}: {
  name: string
  value: string
  order: number
  muted?: boolean
}) => (
  <div className="flex items-center justify-between gap-6 border-t border-[#ececec] py-3.5 tabular-nums">
    <Words order={order} muted={muted}>
      {name}
    </Words>
    <Words order={order} muted={muted}>
      {value}
    </Words>
  </div>
)

const FIELD =
  'flex h-12 items-center justify-between rounded-xl bg-white px-4 shadow-[0_1px_2px_rgba(17,17,18,0.04)] ring-1 ring-[#111112]/8'

/** The checkout as the customer in one country meets it: their language, their money, their way to pay, and the tax they owe. */
const Card = ({ market }: { market: Market }) => {
  const { words, methods, price, tax, total, email, country, lang } = market
  return (
    <div
      aria-hidden
      lang={lang}
      className="relative grid w-full max-w-4xl overflow-hidden rounded-2xl bg-[#fafafa] text-[#111112] shadow-[0_30px_80px_-30px_rgba(17,17,18,0.25)] md:grid-cols-2"
    >
      <div className="flex min-w-0 flex-col justify-between gap-10 p-6 md:p-10">
        <div className="flex flex-col gap-8 md:gap-12">
          <span className="flex items-center gap-3">
            <span className="flex size-8 items-center justify-center rounded-full bg-[#111112] text-white">
              <Text variant="default" as="span" color="inherit">
                A
              </Text>
            </span>
            <Text variant="body" as="span" color="inherit">
              Acme
            </Text>
          </span>
          <div className="flex flex-col gap-3">
            <span className="text-[#6b6c6e]">
              <Text variant="body" as="span" color="inherit">
                10,000 credits
              </Text>
            </span>
            <DisplayTitle as="p" size="clamp(2.5rem, 4.4vw, 3.5rem)">
              <Swap key={total} order={0}>
                {total}
              </Swap>
            </DisplayTitle>
          </div>
        </div>
        <div className="flex flex-col">
          <Line name={words.subtotal} value={price} order={2} muted />
          <Line name={words.tax} value={tax} order={3} muted />
          <Line name={words.total} value={total} order={4} />
        </div>
      </div>
      <div className="flex min-w-0 flex-col gap-6 border-[#ececec] p-6 max-md:border-t md:border-l md:p-10">
        <div className="flex flex-col gap-2">
          <Words order={1} muted>
            {words.email}
          </Words>
          <div className={FIELD}>
            <Words order={1}>{email}</Words>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
          {methods.map(([name, icon], index) => {
            const Icon = ICONS[icon]
            return (
              <div
                key={index}
                className={twMerge(
                  'flex h-20 min-w-0 flex-col justify-between rounded-xl p-3',
                  index === 2 && 'max-md:hidden',
                  index === 0
                    ? 'bg-white shadow-[0_1px_2px_rgba(17,17,18,0.06),0_6px_16px_-8px_rgba(17,17,18,0.18)]'
                    : 'bg-[#f0f0f0] text-[#6b6c6e]',
                )}
              >
                <span className="flex items-center justify-between">
                  <Swap key={icon + name} order={2 + index}>
                    <Icon size={18} strokeWidth={1.75} />
                  </Swap>
                  <span
                    className={
                      index === 0
                        ? 'size-3.5 rounded-full border-4 border-[#111112]'
                        : 'size-3.5 rounded-full border border-[#cfcfcf]'
                    }
                  />
                </span>
                <Swap key={name} order={2 + index}>
                  <Text variant="default" as="span" color="inherit">
                    {name}
                  </Text>
                </Swap>
              </div>
            )
          })}
        </div>
        <div className="flex flex-col gap-2">
          <Words order={5} muted>
            {words.address}
          </Words>
          <div className={FIELD}>
            <Words order={5}>{country}</Words>
            <span className="text-[#8a8b8d]">
              <ChevronDown size={16} />
            </span>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <span className="size-4.5 shrink-0 rounded-[5px] bg-white ring-1 ring-[#111112]/15" />
          <Words order={6} muted>
            {words.business}
          </Words>
        </div>
        <div className="flex h-13 items-center justify-center rounded-full bg-[#111112] text-white">
          <Words order={7}>{words.pay}</Words>
        </div>
      </div>
    </div>
  )
}

/** One checkout that rearranges itself for whoever opens it. It travels by itself until someone picks a country. */
export const LivingCheckout = () => {
  const { ref, inView } = useInView('-25% 0px')
  const still = useReducedMotion() ?? false
  const [current, setCurrent] = useState(0)
  const [chosen, setChosen] = useState(false)
  const [held, setHeld] = useState(false)

  useEffect(() => {
    if (still || chosen || held || !inView) return
    const timer = window.setTimeout(
      () => setCurrent((current + 1) % MARKETS.length),
      BEAT,
    )
    return () => window.clearTimeout(timer)
  }, [still, chosen, held, inView, current])

  return (
    <div
      ref={ref}
      className="relative flex flex-col items-center gap-8 overflow-hidden rounded-lg bg-[#e4e4e4] px-4 pt-6 pb-4 text-[#111112] md:gap-14 md:px-12 md:pt-12 md:pb-20"
      onPointerEnter={() => setHeld(true)}
      onPointerLeave={() => setHeld(false)}
    >
      <Light name="mist-understand" sizes="100vw" quiet />
      <ul
        aria-label="See the checkout in"
        className="relative flex flex-wrap justify-center gap-x-5 md:gap-x-9"
      >
        {MARKETS.map(({ name }, index) => (
          <li key={name}>
            <button
              type="button"
              aria-pressed={index === current}
              onClick={() => {
                setChosen(true)
                setCurrent(index)
              }}
              className={twMerge(
                'cursor-pointer rounded-sm py-2 transition-opacity duration-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0a3cff]',
                index === current
                  ? 'opacity-100'
                  : 'opacity-45 hover:opacity-100',
              )}
            >
              <Text variant="heading-xxs" as="span" color="inherit">
                {name}
              </Text>
            </button>
          </li>
        ))}
      </ul>
      <Card market={MARKETS[current]} />
    </div>
  )
}
