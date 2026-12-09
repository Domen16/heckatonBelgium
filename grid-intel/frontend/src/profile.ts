import { createContext, useContext, useEffect, useState } from 'react'
import type { Profile } from './api'

// The browser keeps the profile id: there are no accounts, and the server stores no names.
const KEY = 'profile-id'
const SKIP = 'onboarding-skipped'
const EVENT = 'profile-changed'

export function getProfileId(): string | null {
  return localStorage.getItem(KEY)
}

export function setProfileId(id: string | null) {
  if (id) {
    localStorage.setItem(KEY, id)
    localStorage.removeItem(SKIP)
  } else localStorage.removeItem(KEY)
  window.dispatchEvent(new Event(EVENT))
}

export const onboardingSkipped = () => localStorage.getItem(SKIP) === '1'
export function skipOnboarding() {
  localStorage.setItem(SKIP, '1')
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

/** The loaded profile, shared by the shell and the pages. */
export type ProfileState = { id: string | null; profile: Profile | null; loading: boolean; refresh: () => void }
export const ProfileContext = createContext<ProfileState>({ id: null, profile: null, loading: false, refresh: () => undefined })
export const useProfile = () => useContext(ProfileContext)

/** Keys this profile follows, of one kind. */
export const tracked = (p: Profile | null, kind: string): string[] =>
  (p?.items ?? []).filter((i) => i.kind === kind && i.state === 'track').map((i) => i.key)

export function initials(label: string): string {
  const w = label.replace(/[^\p{L}\s]/gu, ' ').split(/\s+/).filter(Boolean)
  return ((w[0]?.[0] ?? '') + (w[1]?.[0] ?? '')).toUpperCase() || '·'
}
