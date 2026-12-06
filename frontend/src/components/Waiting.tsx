import { useEffect, useState } from 'react'

/** Shown while a panelist's reply hasn't started streaming, so a slow model doesn't look like a hang. */
export default function Waiting() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => setSeconds(s => s + 1), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <span>
      … waiting {seconds}s
      {seconds >= 20 && ' (the free tier can be slow or rate-limited; it retries automatically)'}
    </span>
  )
}
