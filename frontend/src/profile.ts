import { useEffect, useState } from 'react'

// The browser keeps the profile id: there are no accounts, and the server stores no names.
const KEY = 'profile-id'
const EVENT = 'profile-changed'

export function getProfileId(): string | null {
  return localStorage.getItem(KEY)
}

export function setProfileId(id: string | null) {
  if (id) localStorage.setItem(KEY, id)
  else localStorage.removeItem(KEY)
  window.dispatchEvent(new Event(EVENT))
}

export function useProfileId(): string | null {
  const [id, setId] = useState(getProfileId())
  useEffect(() => {
    const on = () => setId(getProfileId())
    window.addEventListener(EVENT, on)
    window.addEventListener('storage', on)
    return () => { window.removeEventListener(EVENT, on); window.removeEventListener('storage', on) }
  }, [])
  return id
}
