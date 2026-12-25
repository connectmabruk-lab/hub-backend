import { useEffect, useRef, useState } from 'react'
import { publicApi } from './shared'
import './GoogleMapsPicker.css'

export type GooglePlace = {
  place_id: string
  display_name: string
  address: string
  latitude: number
  longitude: number
  address_type: string
}

type PlacesSearchProps = {
  value: string
  onChange: (value: string) => void
  onSelect: (place: GooglePlace) => void
  label: string
}

type GoogleMapInstance = {
  setCenter: (center: { lat: number; lng: number }) => void
  addListener: (event: string, callback: (event: { latLng?: { lat: () => number; lng: () => number } }) => void) => void
}

type GoogleMarkerInstance = {
  setPosition: (position: { lat: number; lng: number }) => void
  addListener: (event: string, callback: () => void) => void
  getPosition: () => { lat: () => number; lng: () => number } | null
}

type GoogleMapsApi = {
  Map: new (element: HTMLElement, options: { center: { lat: number; lng: number }; zoom: number; mapTypeControl: boolean; streetViewControl: boolean }) => GoogleMapInstance
  Marker: new (options: { map: GoogleMapInstance; position: { lat: number; lng: number }; draggable: boolean }) => GoogleMarkerInstance
}

declare global {
  interface Window {
    google?: { maps: GoogleMapsApi }
    pazuriGoogleMapsLoading?: Promise<void>
  }
}

const loadGoogleMaps = (key: string) => {
  if (window.google?.maps) return Promise.resolve()
  if (window.pazuriGoogleMapsLoading) return window.pazuriGoogleMapsLoading

  window.pazuriGoogleMapsLoading = new Promise<void>((resolve, reject) => {
    const script = document.createElement('script')
    const params = new URLSearchParams({
      key,
      loading: 'async',
      v: 'weekly',
    })
    script.src = `https://maps.googleapis.com/maps/api/js?${params.toString()}`
    script.async = true
    script.onload = () => {
      if (window.google?.maps) {
        resolve()
      } else {
        window.pazuriGoogleMapsLoading = undefined
        script.remove()
        reject(new Error('Google Maps loaded but the Maps API was not available.'))
      }
    }
    script.onerror = () => {
      window.pazuriGoogleMapsLoading = undefined
      reject(new Error('Google Maps could not be loaded. Check the restricted browser key and Maps JavaScript API settings.'))
    }
    document.head.appendChild(script)
    window.setTimeout(() => {
      if (window.pazuriGoogleMapsLoading && !window.google?.maps) {
        window.pazuriGoogleMapsLoading = undefined
        reject(new Error('Google Maps timed out. Check your connection and try again.'))
      }
    }, 15000)
  })
  return window.pazuriGoogleMapsLoading
}

export function GooglePlacesSearch({ value, onChange, onSelect, label }: PlacesSearchProps) {
  const [suggestions, setSuggestions] = useState<Array<{ place_id: string; display_name: string; address_type: string }>>([])
  const [loading, setLoading] = useState(false)
  const [selecting, setSelecting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const query = value.trim()
    if (query.length < 2) {
      setSuggestions([])
      setLoading(false)
      setError('')
      return
    }
    let active = true
    const timer = window.setTimeout(() => {
      setLoading(true)
      setError('')
      publicApi.delivery.search(query, 8)
        .then(({ suggestions: results }) => {
          if (active) setSuggestions(results || [])
        })
        .catch((searchError: unknown) => {
          if (active) {
            setSuggestions([])
            setError(searchError instanceof Error ? searchError.message : 'Google Places search is unavailable.')
          }
        })
        .finally(() => {
          if (active) setLoading(false)
        })
    }, 250)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [value])

  const selectSuggestion = async (placeId: string) => {
    setSelecting(true)
    setError('')
    try {
      const place = await publicApi.delivery.placeDetails(placeId)
      onChange(place.display_name)
      onSelect(place)
      setSuggestions([])
    } catch (selectionError) {
      setError(selectionError instanceof Error ? selectionError.message : 'Unable to load Google Place details.')
    } finally {
      setSelecting(false)
    }
  }

  return (
    <div className="google-places-search">
      <label>
        <span>{label}</span>
        <input
          type="search"
          value={value}
          autoComplete="off"
          onChange={(event) => onChange(event.target.value)}
          placeholder="Search neighbourhood, estate, building or address"
        />
      </label>
      {loading && <p role="status">Searching Google Maps…</p>}
      {selecting && <p role="status">Loading selected location…</p>}
      {error && <p role="alert">{error}</p>}
      {suggestions.length > 0 && (
        <ul className="google-places-suggestions" role="listbox">
          {suggestions.map((suggestion) => (
            <li key={suggestion.place_id}>
              <button type="button" role="option" onClick={() => void selectSuggestion(suggestion.place_id)}>
                <span>{suggestion.display_name}</span>
                <small>{suggestion.address_type || 'Google Maps location'}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

type GoogleMapPinProps = {
  place: GooglePlace | null
  onChange: (place: GooglePlace) => void
}

export function GoogleMapPin({ place, onChange }: GoogleMapPinProps) {
  const mapElement = useRef<HTMLDivElement>(null)
  const mapRef = useRef<GoogleMapInstance | null>(null)
  const markerRef = useRef<GoogleMarkerInstance | null>(null)
  const lastPinRef = useRef<{ lat: number; lng: number } | null>(null)
  const [mapError, setMapError] = useState('')
  const browserKey = import.meta.env.VITE_GOOGLE_MAPS_BROWSER_API_KEY?.trim() || ''

  useEffect(() => {
    const handleVisible = () => {
      if (!mapRef.current || !markerRef.current || !place) return
      const center = { lat: place.latitude, lng: place.longitude }
      mapRef.current.setCenter(center)
      markerRef.current.setPosition(center)
      lastPinRef.current = center
    }
    document.addEventListener('visibilitychange', handleVisible)
    window.addEventListener('pageshow', handleVisible)
    window.addEventListener('focus', handleVisible)
    return () => {
      document.removeEventListener('visibilitychange', handleVisible)
      window.removeEventListener('pageshow', handleVisible)
      window.removeEventListener('focus', handleVisible)
    }
  }, [place])

  useEffect(() => {
    if (!place) return
    const center = { lat: place.latitude, lng: place.longitude }
    if (mapRef.current && markerRef.current) {
      const lastPin = lastPinRef.current
      if (!lastPin || lastPin.lat !== center.lat || lastPin.lng !== center.lng) {
        mapRef.current.setCenter(center)
        markerRef.current.setPosition(center)
        lastPinRef.current = center
      }
      return
    }
    if (!browserKey) {
      setMapError('Map editing needs a separate Google Maps browser key restricted to your website and Maps JavaScript API.')
      return
    }
    let active = true
    void loadGoogleMaps(browserKey).then(() => {
      if (!active || !mapElement.current || !window.google?.maps) return
      const map = new window.google.maps.Map(mapElement.current, {
        center,
        zoom: 16,
        mapTypeControl: false,
        streetViewControl: false,
      })
      const marker = new window.google.maps.Marker({ map, position: center, draggable: true })
      map.addListener('click', (event) => {
        if (!event.latLng || !markerRef.current || !place) return
        const latitude = event.latLng.lat()
        const longitude = event.latLng.lng()
        markerRef.current.setPosition({ lat: latitude, lng: longitude })
        lastPinRef.current = { lat: latitude, lng: longitude }
        onChange({ ...place, latitude, longitude })
      })
      marker.addListener('dragend', () => {
        const position = marker.getPosition()
        if (!position || !place) return
        const latitude = position.lat()
        const longitude = position.lng()
        lastPinRef.current = { lat: latitude, lng: longitude }
        onChange({ ...place, latitude, longitude })
      })
      mapRef.current = map
      markerRef.current = marker
      lastPinRef.current = center
      setMapError('')
    }).catch((loadError: unknown) => {
      if (active) setMapError(loadError instanceof Error ? loadError.message : 'Google Maps could not be loaded.')
    })
    return () => {
      active = false
    }
  }, [browserKey, onChange, place])

  if (!place) return null
  return (
    <div className="google-map-pin">
      <div ref={mapElement} className="google-map-pin__canvas" aria-label="Selected delivery location map" />
      {!browserKey && (
        <iframe
          title="Google Maps preview of selected delivery location"
          src={`https://maps.google.com/maps?q=${place.latitude},${place.longitude}&z=16&output=embed`}
          loading="lazy"
          referrerPolicy="no-referrer-when-downgrade"
        />
      )}
      {mapError && <p role="status">{mapError}</p>}
      <small>Coordinates: {place.latitude.toFixed(6)}, {place.longitude.toFixed(6)}. Drag the pin or click the map to adjust it when the restricted browser key is configured.</small>
    </div>
  )
}
