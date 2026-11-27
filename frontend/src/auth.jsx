import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { api, tokens } from './api'
import { Spinner } from './ui'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [me, setMe] = useState(null)
  const [loading, setLoading] = useState(!!tokens.access)

  const reload = useCallback(async () => {
    if (!tokens.access) { setMe(null); setLoading(false); return null }
    try {
      const data = await api('/api/me/')
      setMe(data)
      return data
    } catch (e) {
      if (e.status === 401) setMe(null)
      return null
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { reload() }, [reload])

  // Instagram holati, yangi sovg'a va h.k. 30 soniyada yangilanib turadi
  useEffect(() => {
    if (!me) return undefined
    const t = setInterval(reload, 30000)
    return () => clearInterval(t)
  }, [me, reload])

  const login = async (username, password) => {
    const d = await api('/api/auth/login/', { method: 'POST', body: { username, password }, auth: false })
    tokens.set(d.access, d.refresh)
    await reload()
    return d.role
  }

  const register = async (username, password) => {
    const d = await api('/api/auth/register/', { method: 'POST', body: { username, password }, auth: false })
    tokens.set(d.access, d.refresh)
    await reload()
    return d.role
  }

  const logout = () => {
    tokens.clear()
    setMe(null)
  }

  return <AuthContext.Provider value={{ me, loading, login, register, logout, reload }}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)

export const homeFor = (role) => (role === 'admin' ? '/admin' : '/dashboard')

// /admin/* faqat admin, qolganlari login qilgan user uchun
export function ProtectedRoute({ role, children }) {
  const { me, loading } = useAuth()
  const location = useLocation()
  if (loading) return <div className="center-page"><Spinner /></div>
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace />
  if (role && me.role !== role) return <Navigate to={homeFor(me.role)} replace />
  return children
}
