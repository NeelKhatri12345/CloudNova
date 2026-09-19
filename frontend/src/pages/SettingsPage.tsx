import React, { useEffect, useState } from 'react'
import { useAuth } from '@hooks/index'
import {
  loadUserPreferences,
  saveUserPreferences,
  type UserPreferences,
} from '@/utils/userPreferences'
import {
  Card,
  CardHeader,
  CardBody,
  Button,
  Input,
  Select,
  Toggle,
  AlertBanner,
  SectionHeader,
  PageHeader,
} from '@components/ui'

const SettingsPage: React.FC = () => {
  const { user } = useAuth()
  const [defaultRegion, setDefaultRegion] = useState('us-east-1')
  const [autoSync, setAutoSync] = useState(true)
  const [syncInterval, setSyncInterval] = useState('24')
  const [costAlerts, setCostAlerts] = useState(true)
  const [alertThreshold, setAlertThreshold] = useState('1000')
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [savedSuccess, setSavedSuccess] = useState(false)

  useEffect(() => {
    const prefs = loadUserPreferences()
    setDefaultRegion(prefs.defaultRegion)
    setAutoSync(prefs.autoSync)
    setSyncInterval(prefs.syncInterval)
    setCostAlerts(prefs.costAlerts)
    setAlertThreshold(prefs.alertThreshold)
  }, [])

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaveError(null)
    setIsSaving(true)
    try {
      const prefs: UserPreferences = {
        defaultRegion,
        autoSync,
        syncInterval,
        costAlerts,
        alertThreshold,
      }
      saveUserPreferences(prefs)
      setSavedSuccess(true)
      setTimeout(() => setSavedSuccess(false), 4000)
    } catch {
      setSaveError('Could not save preferences to local storage.')
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <div className="cn-page animate-fade-in">
      {/* Page Header */}
      <PageHeader
        title="Settings"
        subtitle="Account preferences and AWS integration defaults"
      />

      {savedSuccess && (
        <AlertBanner variant="success" onDismiss={() => setSavedSuccess(false)}>
          Preferences saved to your browser. These defaults apply when connecting new AWS accounts.
        </AlertBanner>
      )}
      {saveError && (
        <AlertBanner variant="error" onDismiss={() => setSaveError(null)}>
          {saveError}
        </AlertBanner>
      )}

      {/* Storage note — explicit and honest */}
      <AlertBanner variant="info">
        Preferences below are stored in your <strong>browser's local storage</strong> and apply
        only in this browser session. Server-side settings sync is not yet available.
      </AlertBanner>

      <form onSubmit={handleSave} className="cn-settings-grid">
        {/* User Profile — read-only */}
        <Card>
          <CardHeader>
            <SectionHeader
              title="User Profile"
              description="Your account information — managed by authentication"
            />
          </CardHeader>
          <CardBody>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Input
                id="username"
                label="Username"
                value={user?.username || '—'}
                disabled
              />
              <Input
                id="email"
                label="Email Address"
                value={user?.email || '—'}
                disabled
              />
            </div>
            <p className="text-xs text-[var(--cn-text-muted)] mt-3">
              Profile fields are read-only. Contact your administrator to update account details.
            </p>
          </CardBody>
        </Card>

        {/* AWS Integration Defaults */}
        <Card>
          <CardHeader>
            <SectionHeader
              title="AWS Integration Defaults"
              description="Default settings applied when connecting new accounts"
            />
          </CardHeader>
          <CardBody className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Select
                id="defaultRegion"
                label="Default AWS Region"
                value={defaultRegion}
                onChange={(e) => setDefaultRegion(e.target.value)}
              >
                <option value="us-east-1">us-east-1 (N. Virginia)</option>
                <option value="us-west-2">us-west-2 (Oregon)</option>
                <option value="eu-west-1">eu-west-1 (Ireland)</option>
                <option value="eu-central-1">eu-central-1 (Frankfurt)</option>
                <option value="ap-southeast-1">ap-southeast-1 (Singapore)</option>
                <option value="ap-south-1">ap-south-1 (Mumbai)</option>
              </Select>
              <Select
                id="syncInterval"
                label="Background Sync Interval"
                value={syncInterval}
                onChange={(e) => setSyncInterval(e.target.value)}
                disabled={!autoSync}
              >
                <option value="6">Every 6 hours</option>
                <option value="12">Every 12 hours</option>
                <option value="24">Every 24 hours</option>
              </Select>
            </div>
            <Toggle
              checked={autoSync}
              onChange={setAutoSync}
              label="Enable automated scheduled synchronization"
              description="Background tasks poll Cost Explorer and AWS Inventory automatically when enabled on the server."
            />
          </CardBody>
        </Card>

        {/* Notification thresholds — clearly marked as not yet active */}
        <Card className="cn-settings-grid-full">
          <CardHeader>
            <SectionHeader
              title="Cost Alert Thresholds"
              description="Local preference — alert delivery requires a backend notification service"
            />
          </CardHeader>
          <CardBody className="space-y-4">
            <AlertBanner variant="warning">
              Alert notifications are <strong>not yet active</strong>. These preferences will be
              used once a backend notification service is connected. Configuring them now has no
              effect on current alerting.
            </AlertBanner>
            <Toggle
              checked={costAlerts}
              onChange={setCostAlerts}
              label="Enable cost anomaly notifications (future)"
              description="Alert delivery requires backend notification service — not yet connected."
            />
            {costAlerts && (
              <Input
                id="alertThreshold"
                label="Daily Spend Alert Threshold (USD)"
                type="number"
                min="0"
                value={alertThreshold}
                onChange={(e) => setAlertThreshold(e.target.value)}
                className="max-w-sm"
              />
            )}
          </CardBody>
        </Card>

        <div className="cn-settings-grid-full flex justify-end pt-2">
          <Button type="submit" size="lg" loading={isSaving}>
            Save Preferences
          </Button>
        </div>
      </form>
    </div>
  )
}

export default SettingsPage
