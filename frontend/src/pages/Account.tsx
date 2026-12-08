import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { clearKey, deleteAccount, setWantsEmail, signIn, signOut, type Config, type Me } from '../api'
import { btn } from '../components/live/shared'

type Google = { accounts: { id: {
  initialize: (o: { client_id: string; callback: (r: { credential: string }) => void }) => void
  renderButton: (el: HTMLElement, o: object) => void
} } }
const check = 'flex min-h-11 items-center gap-3'
const link = 'font-medium underline underline-offset-4'

/** Google's own button: it tells us who you are without us ever seeing a password. */
export function SignIn({ clientId, onDone }: { clientId: string; onDone: () => void }) {
  const button = useRef<HTMLDivElement>(null)
  const wantsEmail = useRef<HTMLInputElement>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const script = document.createElement('script')
    script.src = 'https://accounts.google.com/gsi/client'
    script.onload = () => {
      const { id } = (window as unknown as { google: Google }).google.accounts
      id.initialize({
        client_id: clientId,
        callback: r => { setError(''); signIn(r.credential, wantsEmail.current?.checked ?? false).then(onDone).catch(e => setError(e.message)) },
      })
      if (button.current) id.renderButton(button.current, { size: 'large', text: 'continue_with' })
    }
    script.onerror = () => setError("Couldn't load Google sign-in. Check your connection or ad blocker, then reload.")
    document.head.append(script)
    return () => { script.onload = script.onerror = null; script.remove() }
  }, [clientId, onDone])

  return (
    <div className="max-w-xl space-y-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Test an idea on a panel</h1>
        <p className="mt-2 text-zinc-600">Describe your product, ad or idea. A panel of AI personas reacts while you watch, then you get a report. Sign in to keep your studies private to you.</p>
      </div>
      <label className={check}><input ref={wantsEmail} type="checkbox" className="size-5" /> Email me about this app (optional)</label>
      <div ref={button} className="min-h-11 max-w-xs" />
      {error && <p role="alert" className="text-rose-800">{error}</p>}
      <p className="text-sm text-zinc-500">We save your name and email from Google. <Link to="/privacy" className={link}>Privacy</Link></p>
    </div>
  )
}

export function Account({ me, onChange }: { me: Me; onChange: () => void }) {
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const run = (work: Promise<unknown>, then: () => void) => {
    setNote('')
    setError('')
    work.then(then).catch(e => setError(e.message))
  }
  const leave = () => { clearKey(); onChange() }

  return (
    <div className="max-w-xl space-y-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Your account</h1>
        <p className="mt-2 text-zinc-600">{me.name} <span className="break-all">{me.email}</span></p>
      </div>
      <div>
        <label className={check}><input type="checkbox" className="size-5" defaultChecked={me.wants_email}
          onChange={e => run(setWantsEmail(e.target.checked), () => { setNote('Saved'); onChange() })} /> Email me about this app</label>
        <p role="status" className="text-sm text-zinc-600">{note}</p>
      </div>
      {error && <p role="alert" className="text-rose-800">{error}</p>}
      <div className="flex flex-wrap gap-3">
        <button className={btn} onClick={() => run(signOut(), leave)}>Sign out</button>
        <button className={`${btn} text-rose-800`} onClick={() => {
          if (window.confirm('Delete your account and all your studies? This cannot be undone.')) run(deleteAccount(), leave)
        }}>Delete my account</button>
      </div>
    </div>
  )
}

export function Privacy({ contact }: { contact: Config['contact_email'] }) {
  return (
    <div className="max-w-[65ch] space-y-4 text-zinc-700 [&_h2]:pt-2 [&_h2]:font-semibold [&_h2]:text-zinc-900">
      <h1 className="text-3xl font-semibold tracking-tight text-zinc-900">Privacy</h1>
      <h2>What we save</h2>
      <p>Your name, email address and account number from Google. When you first and last used the app, how often, and how many studies you ran. The studies themselves: your brief, the panel, the discussion, the report and any interviews. We don't save an attached PDF.</p>
      <h2>Your API key</h2>
      <p>It stays in your browser. It passes through our server while a study or interview runs, and is never saved there.</p>
      <h2>Who sees it</h2>
      <p>The site's owner sees the list of people who use the app. The app shows your studies only to you, though whoever runs the server could reach its database. What you type goes to the AI provider whose key you use (Google, Groq or OpenAI). On Gemini's free plan, Google may use it to improve its products. We don't sell or share anything else.</p>
      <h2>Email</h2>
      <p>We only email you about the app if you tick the box. You can change that on your account page at any time.</p>
      <h2>Cookies</h2>
      <p>One, to keep you signed in for up to 30 days. No advertising or tracking cookies of ours. Google may set its own when you sign in.</p>
      <h2>Deleting your data</h2>
      <p>"Delete my account" on your account page removes your account and all your studies at once. A mailing list downloaded earlier may still hold your address, so ask us to remove it.</p>
      {contact && <p>Questions: <a href={`mailto:${contact}`} className={link}>{contact}</a></p>}
    </div>
  )
}
