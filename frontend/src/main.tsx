import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import './index.css'
import NewStudy from './pages/NewStudy'
import StudyPage from './pages/Study'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <header className="border-b border-zinc-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-baseline gap-3 px-5 py-4 sm:px-8">
          <Link to="/" className="text-lg font-semibold tracking-tight">Focus Groups Agents</Link>
          <span className="hidden text-sm text-zinc-500 sm:inline">synthetic focus groups with AI personas</span>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-10">
        <Routes>
          <Route path="/" element={<NewStudy />} />
          <Route path="/studies/:id" element={<StudyPage />} />
        </Routes>
      </main>
    </BrowserRouter>
  </StrictMode>,
)
