import { Routes, Route, Navigate } from 'react-router-dom'
import { AuthLayout, MainLayout } from '@layouts/index'
import {
  HomePage,
  LoginPage,
  RegisterPage,
  AccountsPage,
  RecommendationsPage,
  CostsPage,
  ResourcesPage,
  IntelligencePage,
  SettingsPage,
  NotFoundPage,
} from '@pages/index'
import { ProtectedRoute } from '@components/index'
import './App.css'

function App() {
  return (
    <div className="app-shell">
      <Routes>
      {/* Public/Auth Routes */}
      <Route element={<AuthLayout />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
      </Route>

      {/* Protected/Dashboard Routes */}
      <Route element={
        <ProtectedRoute>
          <MainLayout />
        </ProtectedRoute>
      }>
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<HomePage />} />
        <Route path="/accounts" element={<AccountsPage />} />
        <Route path="/recommendations" element={<RecommendationsPage />} />
        <Route path="/costs" element={<CostsPage />} />
        <Route path="/resources" element={<ResourcesPage />} />
        <Route path="/intelligence" element={<IntelligencePage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>

      {/* Catch-all Route */}
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
    </div>
  )
}

export default App
