import { useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { api } from './api'
import { useNow, usePoll } from './hooks'
import Ask from './pages/Ask'
import EventDetail from './pages/EventDetail'
import Events from './pages/Events'
import Explorer from './pages/Explorer'
import Inbox from './pages/Inbox'
import Live from './pages/Live'
import News from './pages/News'
import ProfilePage from './pages/Profile'
import Review from './pages/Review'
import Sources from './pages/Sources'
import { useProfileId } from './profile'
import { getThemeChoice, setThemeChoice, type ThemeChoice } from './theme'

function Heartbeat() {
  const now = useNow(15000)
  const l = usePoll((s) => api.latest(['be.imbalance.si_1m'], s), [], 30000)
  const ts = l.data?.['be.imbalance.si_1m']?.ts
  const age = ts ? (now - new Date(ts).getTime()) / 60000 : null
  if (l.error) return <span className="livedot stale">API unreachable</span>
  if (age === null) return <span className="livedot stale">Waiting for live data</span>
  return <span className={`livedot ${age > 10 ? 'stale' : ''}`} title="Age of the latest 1-minute system imbalance value">{age > 10 ? `Live feed ${Math.round(age)} min behind` : 'Live'}</span>
}

function ThemeToggle() {
  const [choice, setChoice] = useState<ThemeChoice>(getThemeChoice())
  const next: Record<ThemeChoice, ThemeChoice> = { auto: 'light', light: 'dark', dark: 'auto' }
  return (
    <button className="btn" style={{ padding: '4px 10px' }} title="Colour theme" onClick={() => { const n = next[choice]; setThemeChoice(n); setChoice(n) }}>
      {choice === 'auto' ? 'Theme: auto' : choice === 'light' ? 'Theme: light' : 'Theme: dark'}
    </button>
  )
}

function InboxLink() {
  const id = useProfileId()
  const a = usePoll((s) => (id ? api.alerts(id, true, s) : Promise.resolve(null)), [id], 60000)
  const n = a.data?.unread ?? 0
  return <NavLink to="/inbox">Inbox{n > 0 ? <span className="count" aria-label={`${n} unread`}>{n > 99 ? '99+' : n}</span> : null}</NavLink>
}

export default function App() {
  return (
    <>
      <header className="topbar">
        <NavLink to="/" className="brand">
          <img src="/favicon.svg" width={22} height={22} alt="" />
          Grid Intel <small>BE market data</small>
        </NavLink>
        <nav className="nav">
          <NavLink to="/" end>Live</NavLink>
          <NavLink to="/explore">Explorer</NavLink>
          <NavLink to="/events">Events</NavLink>
          <NavLink to="/news">News</NavLink>
          <NavLink to="/ask">Ask</NavLink>
          <InboxLink />
          <NavLink to="/me">My setup</NavLink>
          <NavLink to="/review">Review</NavLink>
          <NavLink to="/sources">Sources</NavLink>
        </nav>
        <span className="spacer" />
        <Heartbeat />
        <ThemeToggle />
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Live />} />
          <Route path="/explore" element={<Explorer />} />
          <Route path="/events" element={<Events />} />
          <Route path="/events/:id" element={<EventDetail />} />
          <Route path="/news" element={<News />} />
          <Route path="/ask" element={<Ask />} />
          <Route path="/inbox" element={<Inbox />} />
          <Route path="/me" element={<ProfilePage />} />
          <Route path="/review" element={<Review />} />
          <Route path="/sources" element={<Sources />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
      <footer>
        Data: <a href="https://opendata.elia.be" target="_blank" rel="noreferrer">Elia Open Data</a> (Elia Open Data Licence) ·{' '}
        <a href="https://api.energy-charts.info" target="_blank" rel="noreferrer">Energy-Charts</a> (CC BY 4.0, Bundesnetzagentur | SMARD.de) ·{' '}
        <a href="https://www.regelleistung.net" target="_blank" rel="noreferrer">regelleistung.net</a> FCR results · RSS feeds of the publishers named on each item.
        Times shown in Brussels time. Hackathon prototype; not an official Elia product.
      </footer>
    </>
  )
}
