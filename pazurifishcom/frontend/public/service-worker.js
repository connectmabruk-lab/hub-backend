const CACHE_NAME = 'pazuri-shell-v1'
const PUBLIC_API_CACHE = 'pazuri-public-api-v1'
const STATIC_EXTENSIONS = /\.(?:css|js|woff2?|png|jpe?g|webp|svg|ico)(?:\?|$)/i

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      cache.addAll(['/', '/manifest.webmanifest', '/favicon.svg'])
    ).then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys
          .filter((key) => key.startsWith('pazuri-') && key !== CACHE_NAME && key !== PUBLIC_API_CACHE)
          .map((key) => caches.delete(key)),
      ))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  const url = new URL(request.url)

  if (request.method !== 'GET') return

  if (url.origin === self.location.origin && request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone()
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy))
          }
          return response
        })
        .catch(async () => (await caches.match(request)) || (await caches.match('/'))),
    )
    return
  }

  if (url.origin === self.location.origin && STATIC_EXTENSIONS.test(url.pathname)) {
    event.respondWith(
      caches.match(request).then((cached) => cached || fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone()
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy))
        }
        return response
      })),
    )
    return
  }

  const publicApiPath = /^\/api\/(?:products(?:\/\d+)?|categories(?:\/homepage)?|offers|deals|content\/hero|blog)(?:[/?]|$)/.test(url.pathname)
  if (url.pathname.startsWith('/api/') && publicApiPath) {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone()
            caches.open(PUBLIC_API_CACHE).then((cache) => cache.put(request, copy))
          }
          return response
        })
        .catch(async () => (await caches.match(request)) || new Response(
          JSON.stringify({ error: 'You appear to be offline. Previously loaded information may be shown instead.' }),
          { status: 503, headers: { 'Content-Type': 'application/json' } },
        )),
    )
  }
})

self.addEventListener('push', (event) => {
  const payload = (() => {
    try {
      return event.data ? event.data.json() : {}
    } catch {
      return { body: event.data ? event.data.text() : '' }
    }
  })()

  const title = payload.title || 'Pazuri Fish'
  const options = {
    body: payload.body || 'A new order notification is available.',
    icon: '/apple-touch-icon.png',
    badge: '/favicon-32x32.png',
    data: { url: payload.url || '/admin' },
    tag: payload.order_number ? `pazuri-order-${payload.order_number}` : 'pazuri-notification',
    renotify: false,
  }
  event.waitUntil(self.registration.showNotification(title, options))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL(event.notification.data?.url || '/admin', self.location.origin)
  if (target.origin !== self.location.origin) target.href = `${self.location.origin}/admin`

  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clients) => {
    const existing = clients.find((client) => new URL(client.url).origin === self.location.origin)
    if (existing) {
      existing.navigate(target.href)
      return existing.focus()
    }
    return self.clients.openWindow(target.href)
  }))
})
