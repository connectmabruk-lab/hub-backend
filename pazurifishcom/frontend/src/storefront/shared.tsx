import { useEffect, useRef, useState, type ImgHTMLAttributes } from 'react'
import { publicApi, authApi, customerApi, walletApi, loyaltyApi, adminApi, apiUrl, clearApiCache, type ApiError } from '../lib/api'

export type Category = 'All Products' | 'Raw Fish Butchery' | 'Cooked Fish & Kraft Kitchen' | 'Combos & Snacks' | 'Others'

export type HomepageCategory = {
  id: number
  name: string
  description?: string
  image_url: string
  display_order: number
  is_active: boolean
  show_on_homepage: boolean
}

export type ProductSpecification = {
  id?: number
  product_id?: number
  label: string
  value?: string
  quantity_value?: number
  unit?: string
  pricing_type?: string
  price?: number
  is_price_overridden?: boolean
  is_available?: boolean
  sort_order?: number
}

export type Product = {
  id: number
  sku?: string
  name: string
  category: string
  category_id?: number
  description: string
  price?: number
  selling_price?: number
  unit: string
  image?: string
  image_url?: string
  stock_quantity?: number
  minimum_stock?: number
  is_available?: boolean
  specifications?: string | ProductSpecification[]
  demo_only?: boolean
  featured?: boolean
  status?: 'Active' | 'Draft' | 'Out of Stock'
  discount_price?: number | null
  serving_sizes?: string[]
  variations?: ProductVariation[]
  variation_id?: number
  variation_name?: string
}

export type ProductVariation = {
  id: number
  product_id: number
  name: string
  size_label: string
  selling_price: number
  price?: number
  stock_quantity: number
  is_active: boolean
  is_default?: boolean
  display_order: number
}

export type CartItem = Product & {
  quantity: number
  variation_id?: number
  variation_name?: string
  menu_poster_id?: number
}

export const CART_STORAGE_KEY = 'pazuri-cart-v1'

export const normalizeCartItems = (value: unknown): CartItem[] => {
  if (!Array.isArray(value)) return []

  const normalized = new Map<string, CartItem>()
  value.forEach((entry) => {
    if (!entry || typeof entry !== 'object') return
    const item = entry as CartItem
    const isMenuPoster = Number.isInteger(item.menu_poster_id) && Number(item.menu_poster_id) > 0
    if (!Number.isInteger(item.id) || (item.id <= 0 && !isMenuPoster)) return
    const quantity = Math.max(1, Math.floor(Number(item.quantity) || 1))
    const cartKey = `${item.id}:${item.variation_id || 0}`
    const existing = normalized.get(cartKey)
    if (existing) {
      existing.quantity += quantity
    } else {
      normalized.set(cartKey, { ...item, quantity })
    }
  })
  return Array.from(normalized.values())
}

export const readCartItems = (): CartItem[] => {
  if (typeof window === 'undefined') return []
  try {
    return normalizeCartItems(JSON.parse(localStorage.getItem(CART_STORAGE_KEY) || '[]'))
  } catch {
    return []
  }
}

export const writeCartItems = (items: CartItem[]) => {
  const normalized = normalizeCartItems(items)
  if (typeof window !== 'undefined') {
    localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(normalized))
    window.dispatchEvent(new CustomEvent('pazuri:cartchange', {
      detail: normalized.reduce((total, item) => total + item.quantity, 0),
    }))
  }
  return normalized
}

export const getProductPricing = (product: Pick<Product, 'price' | 'selling_price' | 'discount_price'>) => {
  const listedPrice = Number(product.price ?? product.selling_price ?? 0)
  const discountPrice = Number(product.discount_price)
  if (Number.isFinite(discountPrice) && discountPrice > 0 && discountPrice < listedPrice) {
    return { price: discountPrice, originalPrice: listedPrice }
  }
  if (Number.isFinite(discountPrice) && discountPrice > listedPrice) {
    return { price: listedPrice, originalPrice: discountPrice }
  }
  return { price: listedPrice, originalPrice: undefined }
}

export const getCartItemPricing = (item: CartItem) => {
  if (item.variation_id) {
    const variationPrice = Number(item.price ?? item.selling_price)
    if (Number.isFinite(variationPrice) && variationPrice > 0) {
      return { price: variationPrice, originalPrice: undefined }
    }
  }
  return getProductPricing(item)
}

export type Offer = {
  id: number
  product_id?: number
  product_name?: string
  title: string
  description: string
  image_url?: string
  badge?: string
  promo_price?: number
  original_price?: number
  discount_type?: string
  discount_value?: number
  is_published?: boolean
  ends_at?: string
  start_date?: string
  expiry_date?: string
  cta_label?: string
  cta_url?: string
  product?: Product
  demo_only?: boolean
  display_location?: string
}

export type Deal = {
  id: number
  title: string
  description: string
  image_url?: string
  deal_type?: string
  original_price?: number
  deal_price?: number
  discount_info?: string
  product_ids?: number[]
  start_date?: string
  end_date?: string
  is_active?: boolean
  is_featured?: boolean
  display_order?: number
  display_location?: string
  discount_percentage?: number
  product?: Product
}

export type DeliveryZone = {
  id: number
  code?: string
  name: string
  fee_kes: number
  minimum_order_amount?: number
  dispatch_hub?: string
  is_active?: boolean
  created_at?: string
  updated_at?: string
}

export type DeliveryDestination = {
  id: number
  zone_id?: number
  fee_kes?: number
  name: string
  type?: string
  corridor?: string
  address?: string
  latitude?: number
  longitude?: number
  is_active?: boolean
  created_at?: string
  updated_at?: string
}

export type BusinessHoursStatus = {
  is_open: boolean
  current_status: string
  next_change?: string
  schedule: Array<{
    day: string
    open_time: string
    close_time: string
    is_closed: boolean
  }>
}

export type LoyaltyRewardProduct = {
  id: number
  name: string
  description: string
  image_url?: string
  points_required: number
  min_available_points?: number
  category?: string
  is_active?: boolean
  display_order?: number
  created_at?: string
  updated_at?: string
}

export type LoyaltyRedemptionRequest = {
  id: number
  account_id: number
  reward_product_id: number
  points_required: number
  status: string
  admin_id?: number
  rejection_reason?: string
  created_at?: string
  updated_at?: string
  processed_at?: string
}

export type HeroContent = {
  title: string
  subtitle: string
  description?: string
  image_url: string
  cta_label?: string
  cta_url?: string
}

export type Promotion = {
  id: number
  title: string
  description: string
  image_url?: string
  badge?: string
  discount_type: 'percentage' | 'fixed'
  discount_value: number
  product_ids: number[]
  category_ids: number[]
  original_price: number
  promo_price: number
  start_date?: string
  end_date?: string
  is_active: boolean
  is_featured: boolean
  display_order: number
  cta_label: string
  cta_url: string
  is_currently_active: boolean
}

export type LoyaltySettings = {
  points_per_kes: string
  point_value_kes: string
  min_redemption_points: string
  max_redemption_percent: string
  min_order_for_points: string
  points_expire_days: string
  earn_on_discounted: string
  earn_on_redeemed_portion: string
  programme_active: string
}

export type LoyaltyAccount = {
  id: number
  customer_name: string
  phone: string
  email: string
  available_points: number
  total_earned: number
  total_redeemed: number
  is_active: boolean
  last_activity_at?: string
  created_at?: string
}

export type LoyaltyTransaction = {
  id: number
  account_id: number
  transaction_type: string
  points: number
  balance_after: number
  reference_type?: string
  reference_id?: string
  description: string
  order_amount?: number
  admin_id?: number
  created_at: string
}

export type LoyaltyRedemption = {
  id: number
  account_id: number
  order_id?: number
  points_reserved: number
  monetary_value: number
  status: 'pending' | 'confirmed' | 'released' | 'expired'
  expires_at: string
  confirmed_at?: string
  created_at: string
}

export type LoyaltyConsent = {
  id: number
  account_id: number
  terms_version: string
  accepted: boolean
  accepted_at?: string
  created_at?: string
}

export type WalletAccount = {
  id: number
  customer_id: number
  balance: number
  total_deposited: number
  total_spent: number
  is_active: boolean
  created_at?: string
}

export type WalletTransaction = {
  id: number
  transaction_id?: number
  account_id: number
  transaction_type: string
  transaction_type_display?: string
  amount: number
  balance_before?: number | null
  balance_after: number
  reference_type?: string
  reference_id?: string
  order_id?: number | null
  payment_method?: string | null
  description: string
  status: string
  admin_id?: number
  created_at: string
}

export type RechargeRequest = {
  id: number
  customer_id: number
  customer_name?: string
  phone?: string
  amount: number
  payment_reference: string
  payment_method: string
  status: 'pending' | 'awaiting_verification' | 'verified_and_credited' | 'rejected' | 'failed' | 'cancelled' | 'expired' | 'payment_mismatch' | 'approved'
  approval_status?: 'awaiting_approval' | 'approved' | 'rejected'
  payment_status?: string
  payment_verified?: boolean
  payment_id?: string | null
  verified_amount?: number | null
  recharge_status?: 'pending' | 'approved' | 'failed'
  wallet_credit_status?: 'pending' | 'completed'
  payment_provider?: string | null
  transaction_reference?: string | null
  pending_recharge_amount?: number
  admin_note?: string
  approved_by?: number
  approved_at?: string
  verification_source?: string
  provider_transaction_ref?: string
  provider_receipt_number?: string
  created_at: string
  updated_at?: string
}

export type LoyaltyTerms = {
  version: string
  title: string
  intro: string
  sections: Array<{
    title: string
    content: string
  }>
  privacy_policy_url: string
  terms_conditions_url: string
  decline_button: string
  accept_button: string
}

export type MpesaTransaction = {
  id: number
  order_id?: number
  loyalty_redemption_id?: number
  phone: string
  customer_name?: string
  amount: number
  account_reference: string
  transaction_desc: string
  checkout_request_id: string
  merchant_request_id: string
  mpesa_receipt_number?: string
  transaction_date?: string
  result_code?: number
  result_desc?: string
  callback_data?: string
  status: 'initiated' | 'pending' | 'completed' | 'failed' | 'cancelled' | 'timeout'
  retry_count: number
  last_retry_at?: string
  created_at: string
  updated_at: string
  completed_at?: string
}

export type MpesaConfig = {
  env: string
  consumer_key: string
  consumer_secret: string
  shortcode: string
  passkey: string
  callback_url: string
  transaction_type: string
  account_reference: string
  is_active: boolean
}

export type Order = {
  id: number
  order_number: string
  tracking_number: string
  idempotency_key: string | null
  customer_name: string
  customer_phone: string
  delivery_area: string
  delivery_address: string
  source: string
  subtotal: number
  discount: number
  delivery_fee: number
  total: number
  order_status: string
  payment_status: string
  whatsapp_status: string
  items: Array<{
    id: number
    product_id: number
    product_name: string
    quantity: number
    unit_price: number
    total_price: number
  }>
  created_at: string
  status_history: Array<{
    id: number
    status: string
    note: string
    created_at: string
  }>
}

// Category name mapping from legacy names to approved categories
export const CATEGORY_NAME_MAP: Record<string, string> = {
  'fish butchery': 'Raw Fish Butchery',
  'fish butcheries': 'Raw Fish Butchery',
  'raw fish': 'Raw Fish Butchery',
  'raw fish butchery': 'Raw Fish Butchery',
  'fish and craft': 'Cooked Fish & Kraft Kitchen',
  'fish & craft': 'Cooked Fish & Kraft Kitchen',
  'fish and craft kitchen': 'Cooked Fish & Kraft Kitchen',
  'fish & craft kitchen': 'Cooked Fish & Kraft Kitchen',
  'fish and kraft kitchen': 'Cooked Fish & Kraft Kitchen',
  'fish & kraft kitchen': 'Cooked Fish & Kraft Kitchen',
  'cooked fish and craft kitchen': 'Cooked Fish & Kraft Kitchen',
  'cooked fish & craft kitchen': 'Cooked Fish & Kraft Kitchen',
  'cooked fish and kraft kitchen': 'Cooked Fish & Kraft Kitchen',
  'cooked fish & kraft kitchen': 'Cooked Fish & Kraft Kitchen',
  'kitchen': 'Cooked Fish & Kraft Kitchen',
  'combos': 'Combos & Snacks',
  'combos and snacks': 'Combos & Snacks',
  'combos & snacks': 'Combos & Snacks',
  'drinks': 'Others',
  'other': 'Others',
  'miscellaneous': 'Others',
  'accessories': 'Others',
  'merchandise': 'Others',
}

export const normalizeCategoryName = (name: string): string => {
  const lower = name.toLowerCase().trim()
  return CATEGORY_NAME_MAP[lower] || name
}

export const categorySlugFor = (name: string) =>
  name.toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')

export const getShopCategories = (categories: HomepageCategory[], includeHidden = false) => {
  const normalized = new Map<string, HomepageCategory>()
  categories
    .filter((category) => category.is_active !== false && (includeHidden || category.show_on_homepage !== false))
    .forEach((category) => {
      const categoryName = normalizeCategoryName(String(category.name || '').trim())
      if (!categoryName) return
      const key = categoryName.toLocaleLowerCase()
      const existing = normalized.get(key)
      if (!existing) {
        normalized.set(key, { ...category, name: categoryName })
        return
      }
      if (category.display_order < existing.display_order) {
        normalized.set(key, { ...existing, ...category, name: categoryName })
      }
    })
  return Array.from(normalized.values())
    .sort((first, second) =>
    first.display_order - second.display_order || first.id - second.id,
  )
}

export const formatInteger = (value: number | string) =>
  new Intl.NumberFormat('en-KE', { maximumFractionDigits: 0 }).format(Number(value) || 0)

export const formatKsh = (value: number | string, fractionDigits = 0) =>
  `KSh ${new Intl.NumberFormat('en-KE', {
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(Number(value) || 0)}`

export const formatPercentage = (value: number | string) =>
  `${formatInteger(value)}%`

const legacyLocalImages: Record<string, string> = {
  '/images/menu/fish-chips.jpg': '/images/products/fish-and-chips.jpg',
  '/images/menu/fillet-chips.jpg': '/images/products/fish-cuts.jpg',
}

const imageDimensions: Record<string, { width: number; height: number }> = {
  '/images/hero-seafood.png': { width: 1000, height: 667 },
  '/images/products/family-combo.jpg': { width: 1000, height: 1500 },
  '/images/products/fish-and-chips.jpg': { width: 1000, height: 667 },
  '/images/products/fish-cuts.jpg': { width: 1000, height: 1333 },
  '/images/products/fresh-drink.jpg': { width: 1000, height: 1500 },
  '/images/products/fresh-fish.jpg': { width: 1000, height: 667 },
  '/images/products/kitchen-meal.jpg': { width: 1000, height: 676 },
  '/images/products/nile-perch.jpg': { width: 1000, height: 667 },
}

export const FALLBACK_PRODUCT_IMAGE = '/images/pazuri-placeholder.svg'

export const localImage = (source?: string, fallback = FALLBACK_PRODUCT_IMAGE) => {
  if (!source) return fallback
  if (legacyLocalImages[source]) return legacyLocalImages[source]
  return source
}

const optimizeStorefrontImage = (source: string) => {
  if (!source.includes('res.cloudinary.com') || !source.includes('/upload/')) return source
  if (source.includes('/upload/f_auto') || source.includes('/upload/q_auto') || source.includes('/upload/w_auto')) return source
  return source.replace('/upload/', '/upload/f_auto,q_auto,w_auto:100:1600/')
}

const cloudinarySrcSet = (source: string) => {
  if (!source.includes('res.cloudinary.com') || !source.includes('/upload/')) return undefined
  const widths = [320, 480, 640, 800, 960]
  const base = source.replace('/upload/', '/upload/')
  return widths.map((width) => {
    const transformed = base.includes('/upload/f_auto')
      ? base.replace(/(\/upload\/[^/]*\/)/, `$1f_auto,q_auto,w_${width}/`)
      : base.replace('/upload/', `/upload/f_auto,q_auto,w_${width},dpr_auto/`)
    return `${transformed} ${width}w`
  }).join(', ')
}

type StorefrontImageProps = Omit<ImgHTMLAttributes<HTMLImageElement>, 'src' | 'srcSet' | 'sizes'> & {
  source?: string
  fallback?: string
  sizes?: string
  className?: string
  mainImage?: boolean
}

export function StorefrontImage({
  source,
  fallback = FALLBACK_PRODUCT_IMAGE,
  sizes = '(max-width: 760px) 72vw, (max-width: 980px) 30vw, 25vw',
  loading = 'lazy',
  decoding = 'async',
  onError,
  className = '',
  mainImage = false,
  ...imageProps
}: StorefrontImageProps) {
  const imageRef = useRef<HTMLImageElement>(null)
  const connection = typeof navigator !== 'undefined'
    ? (navigator as Navigator & { connection?: { saveData?: boolean; effectiveType?: string } }).connection
    : undefined
  const isLowBandwidth = Boolean(connection?.saveData || connection?.effectiveType?.includes('2g'))
  const resolvedLoading = isLowBandwidth && loading === 'eager' ? 'lazy' : loading
  const dimensions = imageDimensions[localImage(source, fallback)] || imageDimensions[source || '']
  const [image, setImage] = useState(
    () => optimizeStorefrontImage(localImage(source, fallback)),
  )
  const fallbackImage = optimizeStorefrontImage(localImage(fallback, fallback))
  const responsiveSourceSet = (() => {
    const sourceSetMap: Record<string, string> = {
      '/images/products/fresh-fish.jpg': '/images/products/fresh-fish-640.webp 640w, /images/products/fresh-fish-1000.webp 1000w',
      '/images/products/fish-and-chips.jpg': '/images/products/fish-and-chips-640.webp 640w, /images/products/fish-and-chips-1000.webp 1000w',
      '/images/products/fish-cuts.jpg': '/images/products/fish-cuts-640.webp 640w, /images/products/fish-cuts-1000.webp 1000w',
      '/images/products/family-combo.jpg': '/images/products/family-combo-640.webp 640w, /images/products/family-combo-1000.webp 1000w',
      '/images/products/fresh-drink.jpg': '/images/products/fresh-drink-640.webp 640w, /images/products/fresh-drink-1000.webp 1000w',
      '/images/products/kitchen-meal.jpg': '/images/products/kitchen-meal-640.webp 640w, /images/products/kitchen-meal-1000.webp 1000w',
      '/images/products/nile-perch.jpg': '/images/products/nile-perch-640.webp 640w, /images/products/nile-perch-1000.webp 1000w',
      '/images/categories/fish-butchery/tilapia.jpg': '/images/products/fresh-fish-640.webp 640w, /images/products/fresh-fish-1000.webp 1000w',
    }
    return (
      sourceSetMap[image]
      || sourceSetMap[source || '']
      || cloudinarySrcSet(image)
      || (mainImage
        ? '/images/products/fresh-fish-640.webp 640w, /images/products/fresh-fish-1000.webp 1000w'
        : undefined)
    )
  })()

  useEffect(() => {
    setImage(optimizeStorefrontImage(localImage(source, fallback)))
    if (imageRef.current) {
      delete imageRef.current.dataset.fallbackApplied
    }
  }, [source, fallback])

  return (
    <img
      {...imageProps}
      ref={imageRef}
      className={className}
      width={imageProps.width ?? dimensions?.width}
      height={imageProps.height ?? dimensions?.height}
      src={image}
      srcSet={responsiveSourceSet}
      sizes={sizes}
      loading={resolvedLoading}
      decoding={decoding}
      onError={(event) => {
        onError?.(event)
        const target = event.currentTarget
        if (target.dataset.fallbackApplied) return
        target.dataset.fallbackApplied = 'true'
        target.removeAttribute('srcset')
        target.removeAttribute('sizes')
        target.src = fallbackImage
        setImage(fallbackImage)
      }}
    />
  )
}

// Re-export API client
export { publicApi, authApi, customerApi, walletApi, loyaltyApi, adminApi, apiUrl, clearApiCache, type ApiError }