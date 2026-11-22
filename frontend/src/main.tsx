import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import './index.css'
import NewStudy from './pages/NewStudy'
import StudyPage from './pages/Study'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto max-w-5xl px-6 py-4">
          <Link to="/" className="text-lg font-semibold">Focus Groups Agents</Link>
          <span className="ml-3 text-sm text-stone-500">synthetic focus groups with AI personas</span>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-8">
        <Routes>
          <Route path="/" element={<NewStudy />} />
          <Route path="/studies/:id" element={<StudyPage />} />
        </Routes>
      </main>
    </BrowserRouter>
  </StrictMode>,
)
