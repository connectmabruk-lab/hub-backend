import { useEffect, useState } from 'react'
import { Home, Minus, Plus, X, RotateCcw, ShoppingCart } from 'lucide-react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import PazuriBrand from '../components/PazuriBrand/PazuriBrand.jsx'
import {
  FALLBACK_PRODUCT_IMAGE,
  formatKsh,
  getProductPricing,
  getShopCategories,
  CART_STORAGE_KEY,
  readCartItems,
  writeCartItems,
  categorySlugFor,
  publicApi,
  localImage,
  StorefrontImage,
  type CartItem,
  type HomepageCategory,
  type Product,
} from './shared'
import { Button, Input, Select, Badge, LoadingState, EmptyState, Modal, ConfirmDialog, ProductCatalogSection } from '../components/SharedComponents'

const LEGACY_CATEGORY_SLUGS: Record<string, string> = {
  'fish-butcheries': 'raw-fish-butchery',
  'fish-butchery': 'raw-fish-butchery',
  raw: 'raw-fish-butchery',
  'fish-and-kraft-kitchen': 'cooked-fish-kraft-kitchen',
  'fish-and-craft-kitchen': 'cooked-fish-kraft-kitchen',
  'cooked-fish-and-kraft-kitchen': 'cooked-fish-kraft-kitchen',
  kitchen: 'cooked-fish-kraft-kitchen',
  combos: 'combos-snacks',
  'combos-and-snacks': 'combos-snacks',
}

export default function CategoryShopPage() {
  const { categorySlug } = useParams()
  const [searchParams] = useSearchParams()
  const resolvedCategorySlug = categorySlug ? (LEGACY_CATEGORY_SLUGS[categorySlug] || categorySlug) : undefined
  const navigate = useNavigate()
  const [products, setProducts] = useState<Product[]>([])
  const [categories, setCategories] = useState<HomepageCategory[]>([])
  const [categoryId, setCategoryId] = useState<number | null>(null)
  const [categoryName, setCategoryName] = useState(() =>
    resolvedCategorySlug ? resolvedCategorySlug.split('-').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ') : 'Shop',
  )
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retryCount, setRetryCount] = useState(0)
  const [cart, setCart] = useState<CartItem[]>(() => {
    return readCartItems()
  })
  const [searchQuery, setSearchQuery] = useState(() => searchParams.get('search') || '')
  const [showOutOfStock, setShowOutOfStock] = useState(false)
  const [deleteConfirm, setDeleteConfirm] = useState<{ id: number; name: string } | null>(null)
  const [filterOpen, setFilterOpen] = useState(false)
  const [productPage, setProductPage] = useState(1)
  const [hasMoreProducts, setHasMoreProducts] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)

  const handleRetry = () => {
    setRetryCount((c) => c + 1)
    setError('')
  }

  const loadProducts = async (page: number, append = false, isCurrent = () => true) => {
    setLoadingMore(true)
    if (!append) setLoading(true)
    setError('')
    try {
      const categoryPayload = await publicApi.categories.list()
      if (!isCurrent()) return
      const categoryList = Array.isArray(categoryPayload.categories) ? categoryPayload.categories : []
      const shopCategories = getShopCategories(categoryList, true)
      const category = shopCategories.find((item) => categorySlugFor(item.name) === resolvedCategorySlug)
      const resolvedName = category?.name || (resolvedCategorySlug ? resolvedCategorySlug.split('-').map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ') : 'Shop')
      if (resolvedCategorySlug && !category) {
        throw new Error('This product category is not available.')
      }
      const productPayload = await publicApi.products.list({
        per_page: 50,
        page,
        ...(category ? { category_id: category.id } : {}),
      })
      if (!isCurrent()) return
      let serverProducts = Array.isArray(productPayload.products) ? productPayload.products : []

      if (category && serverProducts.length === 0) {
        const legacyPayload = await publicApi.products.list({
          per_page: 50,
          page,
          category: category.name,
        })
        if (!isCurrent()) return
        serverProducts = Array.isArray(legacyPayload.products) ? legacyPayload.products : []
      }

      if (append) {
        setProducts((prev) => [...prev, ...serverProducts])
      } else {
        setProducts(serverProducts)
      }
      setCategories(shopCategories)
      setCategoryId(category?.id ?? null)
      setCategoryName(resolvedName)
      setHasMoreProducts(serverProducts.length >= 50)
      setProductPage(page)
    } catch (loadError) {
      if (!isCurrent()) return
      console.error('Unable to load category products.', loadError)
      setError(loadError instanceof Error ? loadError.message : 'Unable to load this category.')
      if (!append) setProducts([])
    } finally {
      if (isCurrent()) {
        setLoading(false)
        setLoadingMore(false)
      }
    }
  }

  const handleLoadMore = () => {
    loadProducts(productPage + 1, true)
  }

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    const load = async () => {
      await loadProducts(1, false, () => active)
    }

    void load()
    return () => {
      active = false
      controller.abort()
    }
  }, [resolvedCategorySlug, retryCount])

  useEffect(() => {
    let lastVisibleAt = 0
    const handleVisible = () => {
      const now = Date.now()
      if (now - lastVisibleAt < 1500) return
      lastVisibleAt = now
      setRetryCount((count) => count + 1)
    }
    window.addEventListener('pazuri-app-visible', handleVisible)
    return () => window.removeEventListener('pazuri-app-visible', handleVisible)
  }, [])

  useEffect(() => {
    writeCartItems(cart)
  }, [cart])

  useEffect(() => {
    const syncCart = (event: StorageEvent) => {
      if (event.key === CART_STORAGE_KEY) setCart(readCartItems())
    }
    window.addEventListener('storage', syncCart)
    return () => window.removeEventListener('storage', syncCart)
  }, [])

  const addToCart = (product: Product) => {
    const variation = (product.variations || []).find((item) => item.id === product.variation_id && item.is_active)
      || (product.variations || []).find((item) => item.is_active && item.is_default)
      || (product.variations || []).find((item) => item.is_active)
    const stock = Number(variation?.stock_quantity ?? product.stock_quantity ?? 0)
    const variationId = variation?.id
    const currentQuantity = cart.find((item) => item.id === product.id && item.variation_id === variationId)?.quantity ?? 0
    if (product.is_available === false || stock <= 0 || currentQuantity >= stock) return

    const existing = cart.find((item) => item.id === product.id && item.variation_id === variationId)
    const price = Number(variation?.selling_price ?? getProductPricing(product).price)
    const nextCart = existing
      ? cart.map((item) => item.id === product.id && item.variation_id === variationId ? { ...item, quantity: item.quantity + 1 } : item)
      : [...cart, {
        ...product,
        quantity: 1,
        price,
        selling_price: price,
        stock_quantity: stock,
        variation_id: variationId,
        variation_name: variation?.size_label || variation?.name,
        image: localImage(product.image_url || product.image),
      }]
    writeCartItems(nextCart)
    setCart(nextCart)
    navigate('/cart')
  }

  const cartTotal = cart.reduce((total, item) => total + (item.variation_id
    ? Number(item.selling_price ?? item.price ?? 0)
    : getProductPricing(item).price) * item.quantity, 0)
  const cartItemCount = cart.reduce((total, item) => total + item.quantity, 0)

  const updateQuantity = (productId: number, delta: number) => {
    setCart((current) => current.flatMap((item) => {
      if (item.id !== productId) return [item]
      const quantity = item.quantity + delta
      if (quantity <= 0) return []
      if (Number(item.stock_quantity ?? 0) > 0 && quantity > Number(item.stock_quantity)) return [item]
      return [{ ...item, quantity }]
    }))
  }

  const removeFromCart = (productId: number) => setCart((current) => current.filter((item) => item.id !== productId))

  const normalizedCategoryName = String(categoryName || '').trim()

  // Get all unique categories from products for the filter tabs
  const allCategories = ['All Products', ...Array.from(new Set(products.map(p => String(p.category || '').trim()).filter(Boolean)))]

  // Apply filters
  const filteredProducts = products.filter((product) => {
    if (!resolvedCategorySlug) return true
    const belongsToCategory = (
      (categoryId !== null && product.category_id === categoryId)
      || String(product.category || '').trim().toLowerCase() === normalizedCategoryName.toLowerCase()
    )
    if (!belongsToCategory) return false
    return true
  }).filter((product) => {
    if (searchQuery) {
      const query = searchQuery.toLowerCase()
      return product.name.toLowerCase().includes(query) || product.description.toLowerCase().includes(query)
    }
    return true
  }).filter((product) => {
    if (!showOutOfStock && (product.is_available === false || Number(product.stock_quantity ?? 0) <= 0)) return false
    return true
  })

  const openCart = () => navigate('/cart')

  return (
    <div className="category-shop-page">
      <header className="detail-topbar">
        <button type="button" className="category-home-button" onClick={() => navigate('/')} aria-label="Pazuri Fish home">
          <Home size={21} aria-hidden="true" />
        </button>
        <button
          type="button"
          className="basket-button"
          onClick={openCart}
          aria-label={`Open shopping basket with ${cartItemCount} items`}
        >
          <ShoppingCart className="cart-icon" size={22} strokeWidth={2} aria-hidden="true" />
          {cartItemCount > 0 && <span className="cart-count">{cartItemCount}</span>}
        </button>
      </header>

      <main className="category-shop-main">
        {/* Category Navigation Tabs - Desktop */}
        <nav className="shop-category-nav desktop-only" aria-label="Product categories">
          {categories.map((category) => (
            <button
              key={category.name}
              type="button"
              className={category.name === categoryName ? 'active' : ''}
              onClick={() => navigate(`/shop/${categorySlugFor(category.name)}`)}
            >
              {category.name}
            </button>
          ))}
        </nav>
        <div className="category-shop-heading">
          <div>
            <h1>{categoryName}</h1>
          </div>
        </div>

        {loading ? (
          <LoadingState message="Loading products…" />
        ) : error ? (
          <EmptyState
            title="Unable to load products"
            message={error}
            action={{ label: 'Retry', onClick: handleRetry }}
          />
        ) : filteredProducts.length === 0 ? (
          <EmptyState
            title="No products found"
            message={searchQuery
              ? `No products match "${searchQuery}" in ${categoryName}.`
              : `No products are available in ${categoryName} right now.`}
            action={{ label: 'Browse All Products', onClick: () => navigate('/shop') }}
          />
        ) : (
          <>
            <ProductCatalogSection
              categories={allCategories}
              products={filteredProducts}
              onAddToCart={addToCart}
              onViewDetails={(product) => navigate(`/products/${product.id}`)}
              showSort={true}
              loading={loading}
            />
            {hasMoreProducts && !loadingMore && (
              <div style={{ textAlign: 'center', marginTop: 'var(--space-8)' }}>
                <Button
                  variant="secondary"
                  size="lg"
                  onClick={handleLoadMore}
                  loading={loadingMore}
                >
                  {loadingMore ? 'Loading...' : 'Load More Products'}
                </Button>
              </div>
            )}
          </>
        )}
      </main>

      <ConfirmDialog
        isOpen={!!deleteConfirm}
        onClose={() => setDeleteConfirm(null)}
        onConfirm={() => {}}
        title="Remove Item"
        message={`Are you sure you want to remove ${deleteConfirm?.name} from your basket?`}
        confirmText="Remove"
        variant="danger"
      />
    </div>
  )
}