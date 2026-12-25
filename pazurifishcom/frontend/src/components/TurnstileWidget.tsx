import { useEffect, useRef } from 'react'

declare global {
  interface Window {
    turnstile?: {
      render: (container: HTMLElement, options: Record<string, unknown>) => string
      remove?: (widgetId: string) => void
    }
  }
}

type Props = {
  onToken: (token: string) => void
  action?: string
}

export default function TurnstileWidget({ onToken, action = 'register' }: Props) {
  const siteKey = import.meta.env.VITE_TURNSTILE_SITE_KEY as string | undefined
  const containerRef = useRef<HTMLDivElement>(null)
  const widgetIdRef = useRef<string | undefined>(undefined)

  useEffect(() => {
    if (!siteKey || !containerRef.current) return

    const renderWidget = () => {
      if (!containerRef.current || !window.turnstile) return
      widgetIdRef.current = window.turnstile.render(containerRef.current, {
        sitekey: siteKey,
        action,
        callback: (token: string) => onToken(token),
        'expired-callback': () => onToken(''),
        'error-callback': () => onToken(''),
      })
    }

    if (window.turnstile) {
      renderWidget()
      return
    }

    const existing = document.querySelector<HTMLScriptElement>('script[data-pazuri-turnstile]')
    if (existing) {
      existing.addEventListener('load', renderWidget, { once: true })
      return
    }

    const script = document.createElement('script')
    script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js'
    script.async = true
    script.defer = true
    script.dataset.pazuriTurnstile = 'true'
    script.addEventListener('load', renderWidget, { once: true })
    document.head.appendChild(script)

    return () => {
      if (widgetIdRef.current && window.turnstile?.remove) {
        window.turnstile.remove(widgetIdRef.current)
      }
    }
  }, [action, onToken, siteKey])

  if (!siteKey) return null
  return <div ref={containerRef} className="pazuri-turnstile" aria-label="Security verification" />
}
