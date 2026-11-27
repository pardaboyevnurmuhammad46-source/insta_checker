// Backend bilan aloqa: JWT tokenlar localStorage'da, access tugasa avtomatik refresh,
// refresh ham tugasa -> /login.

const ACCESS = 'access'
const REFRESH = 'refresh'

export const tokens = {
  get access() { return localStorage.getItem(ACCESS) },
  get refresh() { return localStorage.getItem(REFRESH) },
  set(access, refresh) {
    localStorage.setItem(ACCESS, access)
    if (refresh) localStorage.setItem(REFRESH, refresh)
  },
  clear() {
    localStorage.removeItem(ACCESS)
    localStorage.removeItem(REFRESH)
  },
}

export class ApiError extends Error {
  constructor(message, status, data) {
    super(message)
    this.status = status
    this.data = data
  }
}

function errorText(status, data) {
  if (status === 0) return "Server bilan aloqa yo'q"
  if (data && typeof data === 'object') {
    if (data.detail) return String(data.detail)
    const first = Object.values(data)[0]
    if (first) return String(Array.isArray(first) ? first[0] : first)
  }
  if (status >= 500) return 'Serverda xatolik, birozdan keyin urinib ko\'ring'
  return `Xatolik (${status})`
}

let refreshing = null

async function refreshAccess() {
  if (!tokens.refresh) return false
  // bir vaqtda bir nechta so'rov 401 olsa — bitta refresh yetadi
  refreshing ??= fetch('/api/auth/refresh/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh: tokens.refresh }),
  })
    .then(async (r) => {
      if (!r.ok) return false
      const d = await r.json()
      tokens.set(d.access, d.refresh)
      return true
    })
    .catch(() => false)
    .finally(() => { setTimeout(() => { refreshing = null }, 0) })
  return refreshing
}

export function logoutAndRedirect() {
  tokens.clear()
  if (!location.pathname.startsWith('/login')) {
    location.href = `/login?next=${encodeURIComponent(location.pathname)}`
  }
}

async function send(path, { method = 'GET', body, auth = true } = {}) {
  const headers = {}
  if (auth && tokens.access) headers.Authorization = `Bearer ${tokens.access}`
  let payload = body
  if (body && !(body instanceof FormData)) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  try {
    return await fetch(path, { method, headers, body: payload })
  } catch {
    return null // tarmoq yo'q
  }
}

export async function api(path, opts = {}) {
  let r = await send(path, opts)
  if (r && r.status === 401 && opts.auth !== false && tokens.refresh) {
    if (await refreshAccess()) r = await send(path, opts)
    else { logoutAndRedirect(); throw new ApiError('Sessiya tugadi', 401) }
  }
  if (!r) throw new ApiError("Server bilan aloqa yo'q", 0)
  if (r.status === 204) return null
  const data = await r.json().catch(() => null)
  if (!r.ok) throw new ApiError(errorText(r.status, data), r.status, data)
  return data
}

// Katta video yuklash: progress ko'rsatish uchun XHR
export function upload(path, formData, onProgress) {
  const once = () => new Promise((resolve) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', path)
    if (tokens.access) xhr.setRequestHeader('Authorization', `Bearer ${tokens.access}`)
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(Math.round((e.loaded / e.total) * 100))
    xhr.onload = () => {
      let data = null
      try { data = JSON.parse(xhr.responseText) } catch { /* bo'sh javob */ }
      resolve({ status: xhr.status, data })
    }
    xhr.onerror = () => resolve({ status: 0, data: null })
    xhr.send(formData)
  })
  return (async () => {
    let r = await once()
    if (r.status === 401 && (await refreshAccess())) r = await once()
    if (r.status === 401) { logoutAndRedirect(); throw new ApiError('Sessiya tugadi', 401) }
    if (r.status < 200 || r.status >= 300) throw new ApiError(errorText(r.status, r.data), r.status, r.data)
    return r.data
  })()
}
