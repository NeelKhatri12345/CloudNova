import React, { useState } from 'react'
import { Outlet, NavLink, useNavigate, Link, useLocation } from 'react-router-dom'
import { useAuth, useAwsAccounts } from '@hooks/index'
import './MainLayout.css'

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: 'dashboard' },
  { to: '/accounts', label: 'AWS Accounts', icon: 'accounts' },
  { to: '/resources', label: 'Inventory', icon: 'inventory' },
  { to: '/intelligence', label: 'Intelligence', icon: 'intelligence' },
  { to: '/costs', label: 'Cost Analysis', icon: 'costs' },
  { to: '/recommendations', label: 'Recommendations', icon: 'recommendations' },
] as const

const SYSTEM_ITEMS = [
  { to: '/settings', label: 'Settings', icon: 'settings' },
] as const

function NavIcon({ name }: { name: string }) {
  const cls = 'cn-nav-icon'
  switch (name) {
    case 'dashboard':
      return (
        <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
          <path strokeLinecap="round" strokeLinejoin="round" d="M4 6a2 2 0 012-2h2a2 2 0 012 2v4a2 2 0 01-2 2H6a2 2 0 01-2-2V6zM14 6a2 2 0 012-2h2a2 2 0 012 2v4a2 2 0 01-2 2h-2a2 2 0 01-2-2V6zM4 16a2 2 0 012-2h2a2 2 0 012 2v4a2 2 0 01-2 2H6a2 2 0 01-2-2v-4zM14 16a2 2 0 012-2h2a2 2 0 012 2v4a2 2 0 01-2 2h-2a2 2 0 01-2-2v-4z" />
        </svg>
      )
    case 'accounts':
      return (
        <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 15a4 4 0 004 4h9a5 5 0 10-.1-9.999 5.002 5.002 0 10-9.78 2.096A4.001 4.001 0 003 15z" />
        </svg>
      )
    case 'inventory':
      return (
        <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
          <path strokeLinecap="round" strokeLinejoin="round" d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4" />
        </svg>
      )
    case 'intelligence':
      return (
        <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 3H5a2 2 0 00-2 2v4m6-6h10a2 2 0 012 2v4M9 3v18m0 0h10a2 2 0 002-2V9M9 21H5a2 2 0 01-2-2V9m0 0h18" />
        </svg>
      )
    case 'costs':
      return (
        <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 002 2h2a2 2 0 002-2z" />
        </svg>
      )
    case 'recommendations':
      return (
        <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
        </svg>
      )
    case 'settings':
      return (
        <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
          <path strokeLinecap="round" strokeLinejoin="round" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
          <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
        </svg>
      )
    default:
      return null
  }
}

/** Derive the current page label from location for the mobile header. */
function usePageTitle(): string {
  const { pathname } = useLocation()
  const all = [...NAV_ITEMS, ...SYSTEM_ITEMS]
  const match = all.find(item => pathname === item.to || pathname.startsWith(item.to + '/'))
  return match?.label ?? 'CloudNova'
}

const MainLayout: React.FC = () => {
  const navigate = useNavigate()
  const { logout, user } = useAuth()
  const { data: accountsData, isLoading: accountsLoading, isError: accountsError } = useAwsAccounts()
  const [isMobileOpen, setIsMobileOpen] = useState(false)
  const [isUserMenuOpen, setIsUserMenuOpen] = useState(false)
  const pageTitle = usePageTitle()

  const connectedCount = accountsData?.total ?? 0
  const connectionStatusTitle = accountsLoading
    ? 'Checking accounts…'
    : accountsError
      ? 'Account status unavailable'
      : connectedCount > 0
        ? 'AWS Connection'
        : 'No accounts connected'
  const connectionStatusSub = accountsLoading
    ? 'Loading…'
    : accountsError
      ? 'Retry from AWS Accounts'
      : connectedCount > 0
        ? `${connectedCount} active account${connectedCount !== 1 ? 's' : ''}`
        : 'Connect an account to begin'

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `cn-nav-link ${isActive ? 'cn-nav-link-active' : ''}`

  const userInitials = (user?.username?.substring(0, 2) || 'CN').toUpperCase()

  const renderNav = (onNavigate?: () => void) => (
    <>
      <div className="cn-nav-section-label">Navigation</div>
      {NAV_ITEMS.map((item) => (
        <NavLink key={item.to} to={item.to} className={navLinkClass} onClick={onNavigate}>
          <NavIcon name={item.icon} />
          {item.label}
        </NavLink>
      ))}
      <div className="cn-nav-section-label mt-5">System</div>
      {SYSTEM_ITEMS.map((item) => (
        <NavLink key={item.to} to={item.to} className={navLinkClass} onClick={onNavigate}>
          <NavIcon name={item.icon} />
          {item.label}
        </NavLink>
      ))}
    </>
  )

  return (
    <div className="app-layout">
      {/* Desktop Sidebar */}
      <aside className="app-sidebar hidden lg:flex">
        <Link to="/dashboard" className="cn-sidebar-brand" title="CloudNova Dashboard">
          <div className="cn-sidebar-logo">CN</div>
          <div className="cn-sidebar-title">CloudNova</div>
        </Link>

        <nav className="flex-1 px-3 py-4 overflow-y-auto">{renderNav()}</nav>

        <div className="shrink-0 pb-3 mt-auto">
          <div className="cn-sidebar-status">
            <span
              className={`cn-sidebar-status-dot ${
                accountsError
                  ? 'cn-sidebar-status-dot-error'
                  : connectedCount > 0
                    ? ''
                    : 'cn-sidebar-status-dot-idle'
              }`}
            />
            <div className="min-w-0">
              <p className="cn-sidebar-status-title truncate">{connectionStatusTitle}</p>
              <p className="cn-sidebar-status-sub truncate">{connectionStatusSub}</p>
            </div>
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {isMobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setIsMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative flex flex-col w-[260px] bg-[var(--cn-bg-sidebar)] border-r border-[var(--cn-border)] h-full z-10 animate-slide-in">
            <div className="cn-sidebar-brand justify-between">
              <Link
                to="/dashboard"
                className="flex items-center gap-2.5 no-underline"
                onClick={() => setIsMobileOpen(false)}
              >
                <div className="cn-sidebar-logo">CN</div>
                <div className="cn-sidebar-title">CloudNova</div>
              </Link>
              <button
                onClick={() => setIsMobileOpen(false)}
                className="text-[var(--cn-text-muted)] hover:text-white p-1.5 rounded-md hover:bg-white/[0.06] transition-colors cursor-pointer"
                aria-label="Close navigation"
              >
                <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
            <nav className="flex-1 px-3 py-4 overflow-y-auto">
              {renderNav(() => setIsMobileOpen(false))}
            </nav>
            {/* Status at bottom of mobile drawer */}
            <div className="shrink-0 pb-3">
              <div className="cn-sidebar-status">
                <span
                  className={`cn-sidebar-status-dot ${
                    accountsError
                      ? 'cn-sidebar-status-dot-error'
                      : connectedCount > 0
                        ? ''
                        : 'cn-sidebar-status-dot-idle'
                  }`}
                />
                <div className="min-w-0">
                  <p className="cn-sidebar-status-title truncate">{connectionStatusTitle}</p>
                  <p className="cn-sidebar-status-sub truncate">{connectionStatusSub}</p>
                </div>
              </div>
            </div>
          </aside>
        </div>
      )}

      {/* Main Workspace */}
      <div className="app-main">
        <header className="app-header">
          {/* Left: hamburger (mobile) + page title */}
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setIsMobileOpen(true)}
              className="lg:hidden p-2 -ml-1.5 rounded-lg text-[var(--cn-text-secondary)] hover:text-white hover:bg-white/[0.06] transition-colors cursor-pointer shrink-0"
              aria-label="Open navigation"
            >
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            </button>

            {/* Page title — visible on mobile, hidden on desktop (sidebar shows nav) */}
            <span className="lg:hidden text-sm font-semibold text-[var(--cn-text)] truncate">
              {pageTitle}
            </span>

            {/* CloudNova wordmark — desktop only, when sidebar exists */}
            <span className="hidden lg:inline-flex items-center gap-1.5 text-xs text-[var(--cn-text-muted)] font-medium select-none">
              <svg className="w-3.5 h-3.5 text-violet-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
                <path strokeLinecap="round" strokeLinejoin="round" d="M3 15a4 4 0 004 4h9a5 5 0 10-.1-9.999 5.002 5.002 0 10-9.78 2.096A4.001 4.001 0 003 15z" />
              </svg>
              AWS FinOps Platform
            </span>
          </div>

          {/* Right: User dropdown */}
          <div className="relative shrink-0">
            <button
              onClick={() => setIsUserMenuOpen(!isUserMenuOpen)}
              className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg hover:bg-white/[0.06] border border-transparent hover:border-[var(--cn-border)] transition-all cursor-pointer group"
              aria-expanded={isUserMenuOpen}
              aria-haspopup="true"
            >
              <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-indigo-500 via-purple-600 to-violet-700 flex items-center justify-center text-white text-xs font-bold tracking-tight shadow-sm ring-1 ring-white/10 shrink-0">
                {userInitials}
              </div>
              <div className="hidden sm:flex flex-col text-left">
                <span className="text-xs font-semibold text-[var(--cn-text)] leading-tight">
                  {user?.username || 'User'}
                </span>
                <span className="text-[10px] text-emerald-400 font-medium leading-tight">
                  Active
                </span>
              </div>
              <svg
                className={`hidden sm:block w-3.5 h-3.5 text-[var(--cn-text-muted)] transition-transform duration-200 ${isUserMenuOpen ? 'rotate-180' : ''}`}
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth="2"
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
              </svg>
            </button>

            {isUserMenuOpen && (
              <>
                <div className="fixed inset-0 z-40" onClick={() => setIsUserMenuOpen(false)} />
                <div className="absolute right-0 mt-2 w-64 cn-card shadow-2xl z-50 animate-fade-in !p-0 overflow-hidden border border-[var(--cn-border-hover)] bg-[var(--cn-bg-card)]/95 backdrop-blur-xl">
                  {/* User info header */}
                  <div className="p-3.5 border-b border-[var(--cn-border)] bg-white/[0.02]">
                    <div className="flex items-center gap-3">
                      <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-indigo-500 via-purple-600 to-violet-700 flex items-center justify-center text-white text-sm font-bold tracking-tight shrink-0 shadow-sm ring-1 ring-white/10">
                        {userInitials}
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="text-xs font-semibold text-[var(--cn-text)] truncate">
                          {user?.username || 'User'}
                        </p>
                        <p className="text-[11px] text-[var(--cn-text-muted)] truncate">
                          {user?.email || '—'}
                        </p>
                        <div className="flex items-center gap-1 mt-0.5">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                          <span className="text-[10px] text-emerald-400 font-medium">Active session</span>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Menu items */}
                  <div className="p-1.5 space-y-0.5">
                    <NavLink
                      to="/settings"
                      onClick={() => setIsUserMenuOpen(false)}
                      className="flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-[var(--cn-text-secondary)] hover:text-white hover:bg-white/[0.06] rounded-md transition-colors"
                    >
                      <svg className="w-4 h-4 text-[var(--cn-text-muted)]" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
                        <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                      </svg>
                      Account Settings
                    </NavLink>
                  </div>

                  <div className="p-1.5 border-t border-[var(--cn-border)]">
                    <button
                      onClick={() => { setIsUserMenuOpen(false); handleLogout() }}
                      className="w-full flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-red-400 hover:text-red-300 hover:bg-red-500/10 rounded-md transition-colors cursor-pointer"
                    >
                      <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.75">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
                      </svg>
                      Sign out
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        </header>

        <main className="app-content">
          <div className="app-page">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}

export default MainLayout
