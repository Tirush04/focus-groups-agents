import { useCallback, useEffect, useState } from 'react'
import { BrowserRouter, Link, Route, Routes, useParams } from 'react-router-dom'
import { getConfig, SIGNED_OUT, type Config } from './api'
import { Account, Privacy, SignIn } from './pages/Account'
import ApiKey from './pages/ApiKey'
import NewStudy from './pages/NewStudy'
import StudyPage from './pages/Study'
import Users from './pages/Users'

/** A fresh page (and fresh state) for every study, so one study's guesses never leak into another. */
const StudyKeyed = () => <StudyPage key={useParams().id} />
const navLink = 'text-sm font-medium text-zinc-600 underline underline-offset-4 hover:text-zinc-900'

export default function App() {
  const [config, setConfig] = useState<Config | null>(null)
  const [failed, setFailed] = useState(false)
  const refresh = useCallback(() => {
    getConfig().then(c => { setConfig(c); setFailed(false) }).catch(() => setFailed(true))
  }, [])
  useEffect(() => {
    refresh()
    window.addEventListener(SIGNED_OUT, refresh)
    return () => window.removeEventListener(SIGNED_OUT, refresh)
  }, [refresh])

  const open = config && (!config.google_client_id || config.user)  // a private server, or signed in
  return (
    <BrowserRouter>
      <header className="border-b border-zinc-200 bg-white print:hidden">
        <div className="mx-auto flex max-w-6xl flex-wrap items-baseline gap-x-4 gap-y-1 px-5 py-4 sm:px-8">
          <Link to="/" className="text-lg font-semibold tracking-tight">Focus Groups Agents</Link>
          <span className="hidden text-sm text-zinc-500 md:inline">synthetic focus groups with AI personas</span>
          {open && <nav className="ml-auto flex gap-4">
            {config.user?.is_admin && <Link to="/users" className={navLink}>Users</Link>}
            <Link to="/key" className={navLink}>API key</Link>
            {config.user && <Link to="/account" className={navLink}>Account</Link>}
          </nav>}
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-10">
        {!config && failed && <p role="alert">Can't reach the server. If it's just waking up, wait a minute. <button className={navLink} onClick={refresh}>Try again</button></p>}
        {config && <Routes>
          {config.google_client_id && <Route path="/privacy" element={<Privacy contact={config.contact_email} />} />}
          {!open && <Route path="*" element={<SignIn clientId={config.google_client_id} onDone={refresh} />} />}
          {open && <>
            <Route path="/" element={<NewStudy />} />
            <Route path="/key" element={<ApiKey />} />
            <Route path="/studies/:id" element={<StudyKeyed />} />
            {config.user && <Route path="/account" element={<Account me={config.user} onChange={refresh} />} />}
            {config.user?.is_admin && <Route path="/users" element={<Users />} />}
            <Route path="*" element={<p>Page not found. <Link to="/" className={navLink}>Back to the start</Link></p>} />
          </>}
        </Routes>}
      </main>
      {config?.google_client_id && open && <footer className="mx-auto max-w-6xl px-5 pb-8 sm:px-8 print:hidden"><Link to="/privacy" className={navLink}>Privacy</Link></footer>}
    </BrowserRouter>
  )
}
