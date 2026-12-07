import { useEffect, useState } from 'react'
import { listUsers, type AppUser } from '../api'

const day = (seconds: number) => new Date(seconds * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** For the site's owner: who uses the app. Never what they asked. */
export default function Users() {
  const [users, setUsers] = useState<AppUser[] | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { listUsers().then(setUsers).catch(e => setError(e.message)) }, [])

  if (error) return <p role="alert" className="text-rose-800">{error}</p>
  if (!users) return <p className="text-zinc-500">Loading…</p>
  const agreed = users.filter(u => u.wants_email).length
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Users</h1>
        <p className="mt-2 text-zinc-600">{count(users.length, 'person', 'people')}, {count(users.reduce((n, u) => n + u.studies, 0), 'study', 'studies')}. {agreed} agreed to be emailed.</p>
        <a href="/api/admin/users.csv" download className="inline-flex min-h-11 items-center text-sm font-medium underline underline-offset-4">Download the mailing list</a>
        <p className="text-sm text-zinc-500">The download has only the people who agreed. Email nobody else.</p>
      </div>
      <div className="overflow-x-auto rounded-lg border border-zinc-200 bg-white">
        <table className="w-full whitespace-nowrap text-left text-sm [&_td]:px-4 [&_td]:py-3 [&_th]:px-4 [&_th]:py-3 [&_th]:font-medium">
          <thead className="border-b border-zinc-200 text-zinc-500"><tr><th>Name</th><th>Email</th><th>Joined</th><th>Last seen</th><th>Visits</th><th>Studies</th><th>Email OK</th></tr></thead>
          <tbody className="divide-y divide-zinc-200">
            {users.map(u => <tr key={u.email}><td>{u.name}</td><td>{u.email}</td><td>{day(u.created_at)}</td><td>{day(u.last_seen)}</td><td>{u.visits}</td><td>{u.studies}</td><td>{u.wants_email ? 'Yes' : 'No'}</td></tr>)}
          </tbody>
        </table>
      </div>
    </div>
  )
}
