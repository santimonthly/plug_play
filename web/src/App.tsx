import { Link, Route, Routes } from 'react-router-dom'
import Search from './pages/Search'
import Company from './pages/Company'
import Claim from './pages/Claim'
import Workspace from './pages/Workspace'

export default function App() {
  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-line bg-white">
        <div className="mx-auto max-w-6xl px-6 h-14 flex items-center justify-between">
          <Link to="/" className="font-semibold tracking-tight text-brand text-lg">monthly</Link>
          <nav className="text-sm text-ink-2 flex gap-6">
            <Link to="/" className="hover:text-ink">Buscar empresas</Link>
          </nav>
        </div>
      </header>
      <main className="flex-1">
        <Routes>
          <Route path="/" element={<Search />} />
          <Route path="/empresa/:slug" element={<Company />} />
          <Route path="/reclamar/:slug" element={<Claim />} />
          <Route path="/w/:id/*" element={<Workspace />} />
        </Routes>
      </main>
      <footer className="border-t border-line text-xs text-ink-2">
        <div className="mx-auto max-w-6xl px-6 py-4">MVP local · Monthly plug &amp; play</div>
      </footer>
    </div>
  )
}
