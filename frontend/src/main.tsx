import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes, useParams } from 'react-router-dom'
import './index.css'
import ApiKey from './pages/ApiKey'
import NewStudy from './pages/NewStudy'
import StudyPage from './pages/Study'

/** A fresh page (and fresh state) for every study, so one study's guesses never leak into another. */
const StudyKeyed = () => <StudyPage key={useParams().id} />

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <header className="border-b border-zinc-200 bg-white print:hidden">
        <div className="mx-auto flex max-w-6xl items-baseline gap-3 px-5 py-4 sm:px-8">
          <Link to="/" className="text-lg font-semibold tracking-tight">Focus Groups Agents</Link>
          <span className="hidden text-sm text-zinc-500 sm:inline">synthetic focus groups with AI personas</span>
          <Link to="/key" className="ml-auto text-sm font-medium text-zinc-600 underline underline-offset-4 hover:text-zinc-900">API key</Link>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-10">
        <Routes>
          <Route path="/" element={<NewStudy />} />
          <Route path="/key" element={<ApiKey />} />
          <Route path="/studies/:id" element={<StudyKeyed />} />
        </Routes>
      </main>
    </BrowserRouter>
  </StrictMode>,
)
