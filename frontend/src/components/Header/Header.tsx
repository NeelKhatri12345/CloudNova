import React from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '@hooks/index'
import './Header.css'

interface HeaderProps {
  title?: string
}

const Header: React.FC<HeaderProps> = ({ title = 'CloudNova' }) => {
  const { logout, user } = useAuth()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  const activeStyle = ({ isActive }: { isActive: boolean }) =>
    `nav-link ${isActive ? 'nav-link-active' : ''}`

  return (
    <header className="header bg-gray-950/80 backdrop-blur-md border-b border-gray-900 sticky top-0 z-50">
      <div className="header-content w-full px-4 h-16 flex items-center justify-between">
        <Link to="/" className="header-logo flex items-center gap-2">
          <span className="text-2xl font-black bg-gradient-to-r from-indigo-400 via-purple-400 to-pink-400 bg-clip-text text-transparent">
            {title}
          </span>
        </Link>

        <nav className="header-nav flex items-center gap-6">
          <NavLink to="/dashboard" className={activeStyle}>Dashboard</NavLink>
          <NavLink to="/accounts" className={activeStyle}>Accounts</NavLink>
          <NavLink to="/recommendations" className={activeStyle}>Recommendations</NavLink>
          <NavLink to="/costs" className={activeStyle}>Explorer</NavLink>
          <NavLink to="/resources" className={activeStyle}>Resources</NavLink>
        </nav>

        <div className="flex items-center gap-4">
          {user && (
            <span className="text-gray-400 text-sm font-medium hidden sm:inline">
              Hi, <span className="text-gray-200">{user.username}</span>
            </span>
          )}
          <button
            onClick={handleLogout}
            className="text-gray-300 hover:text-white bg-gray-900 hover:bg-gray-800 border border-gray-800 rounded-xl px-4 py-2 text-sm font-semibold transition-all duration-200 active:scale-95 cursor-pointer"
          >
            Logout
          </button>
        </div>
      </div>
    </header>
  )
}

export default Header
