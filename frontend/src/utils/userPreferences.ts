/**
 * Client-side user preferences (localStorage).
 * Server-side settings API is not yet available — preferences persist locally
 * and are used to pre-fill forms where applicable.
 */

export interface UserPreferences {
  defaultRegion: string
  autoSync: boolean
  syncInterval: string
  costAlerts: boolean
  alertThreshold: string
}

const STORAGE_KEY = 'cloudnova_user_preferences'

const DEFAULTS: UserPreferences = {
  defaultRegion: 'us-east-1',
  autoSync: true,
  syncInterval: '24',
  costAlerts: true,
  alertThreshold: '1000',
}

export function loadUserPreferences(): UserPreferences {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return { ...DEFAULTS }
    return { ...DEFAULTS, ...JSON.parse(raw) }
  } catch {
    return { ...DEFAULTS }
  }
}

export function saveUserPreferences(prefs: UserPreferences): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs))
}

export function getDefaultAwsRegion(): string {
  return loadUserPreferences().defaultRegion
}
