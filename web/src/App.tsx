import { Link, Route, Routes } from 'react-router-dom'
import Search from './pages/Search'
import Company from './pages/Company'
import Claim from './pages/Claim'
import Workspace from './pages/Workspace'

export default function App() {
  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-20 px-4 pt-3">
        <div className="mx-auto max-w-6xl h-16 px-6 rounded-full flex items-center justify-between text-white bg-brand/95 backdrop-blur-md shadow-[0_14px_30px_-18px_rgb(61_82_255/0.9)]">
          <Link to="/" className="text-2xl font-semibold tracking-tight leading-none">
            <span className="relative">m<span className="absolute -top-0.5 left-0 h-1 w-1.5 rounded-full bg-mint" aria-hidden /></span>onthly
          </Link>
          <nav className="flex items-center gap-2 text-[15px]">
            <Link to="/" className="hidden sm:inline px-3 hover:text-mint">Buscar empresas</Link>
            <a href="https://monthly.la" className="btn-outline-light !py-1.5">Agenda llamada</a>
            <a href="https://monthly.la" className="btn-light !py-1.5">Ingresar</a>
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
      <footer className="border-t border-line text-xs text-ink-2 bg-white">
        <div className="mx-auto max-w-6xl px-6 py-5 flex justify-between">
          <span>© Monthly · Plataforma financiera con AI para empresas</span><span>MVP local</span>
        </div>
      </footer>
    </div>
  )
}
