import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, ProtectedRoute, homeFor, useAuth } from './auth'
import { AdminLayout, UserLayout } from './Layout'
import { Spinner } from './ui'
import Login from './pages/Login'
import LinkPage from './pages/LinkPage'
import Dashboard from './pages/user/Dashboard'
import Upload from './pages/user/Upload'
import Videos from './pages/user/Videos'
import VideoDetail from './pages/user/VideoDetail'
import Prizes from './pages/user/Prizes'
import Profile from './pages/user/Profile'
import AdminDashboard from './pages/admin/AdminDashboard'
import Users from './pages/admin/Users'
import UserDetail from './pages/admin/UserDetail'
import AdminVideos from './pages/admin/AdminVideos'
import AdminPrizes from './pages/admin/AdminPrizes'
import System from './pages/admin/System'
import AiSettings from './pages/admin/AiSettings'
import AdminVideoDetail from './pages/admin/AdminVideoDetail'
import './styles.css'

function Home() {
  const { me, loading } = useAuth()
  if (loading) return <div className="center-page"><Spinner /></div>
  return <Navigate to={me ? homeFor(me.role) : '/login'} replace />
}

const user = (el) => <ProtectedRoute role="user">{el}</ProtectedRoute>

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Login register />} />
          <Route path="/l/:token" element={<LinkPage />} />

          <Route element={user(<UserLayout />)}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/upload" element={<Upload />} />
            <Route path="/videos" element={<Videos />} />
            <Route path="/videos/:id" element={<VideoDetail />} />
            <Route path="/prizes" element={<Prizes />} />
            <Route path="/profile" element={<Profile />} />
          </Route>

          <Route path="/admin" element={<ProtectedRoute role="admin"><AdminLayout /></ProtectedRoute>}>
            <Route index element={<AdminDashboard />} />
            <Route path="users" element={<Users />} />
            <Route path="users/:id" element={<UserDetail />} />
            <Route path="videos" element={<AdminVideos />} />
            <Route path="videos/:id" element={<AdminVideoDetail />} />
            <Route path="ai" element={<AiSettings />} />
            <Route path="prizes" element={<AdminPrizes />} />
            <Route path="system" element={<System />} />
          </Route>

          <Route path="*" element={<Home />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
)
