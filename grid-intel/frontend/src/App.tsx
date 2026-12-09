import { lazy, Suspense, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import {
  Activity, Factory, Home as HomeIcon, Inbox as InboxIcon, LineChart, Menu, MessageSquareText, Monitor, Moon,
  Newspaper, ShieldCheck, SlidersHorizontal, Sun, UserRound, Zap,
} from 'lucide-react'
import { api } from './api'
import { Logo } from './components/brand'
import { useNow, usePoll } from './hooks'
import { initials, onboardingSkipped, ProfileContext, setProfileId, useProfile, useProfileId } from './profile'
import { getThemeChoice, setThemeChoice, type ThemeChoice } from './theme'
import EventDetail from './pages/EventDetail'
import Events from './pages/Events'
import Home from './pages/Home'
import Inbox from './pages/Inbox'
import Live from './pages/Live'
import News from './pages/News'
import Outages from './pages/Outages'
import Welcome from './pages/Welcome'

const Ask = lazy(() => import('./pages/Ask'))
const Explorer = lazy(() => import('./pages/Explorer'))
const ProfilePage = lazy(() => import('./pages/Profile'))
const Admin = lazy(() => import('./pages/Admin'))

function Heartbeat() {
  const now = useNow(15000)
  const l = usePoll((s) => api.latest(['be.imbalance.si_1m'], s), [], 30000)
  const ts = l.data?.['be.imbalance.si_1m']?.ts
  const age = ts ? (now - new Date(ts).getTime()) / 60000 : null
  if (l.error) return <span className="livedot stale">API unreachable</span>
  if (age === null) return <span className="livedot stale">Connecting</span>
  return <span className={`livedot ${age > 10 ? 'stale' : ''}`} title="Age of the latest 1-minute system imbalance value">{age > 10 ? `Feed ${Math.round(age)} min behind` : 'Live data'}</span>
}

function ThemeToggle() {
  const [choice, setChoice] = useState<ThemeChoice>(getThemeChoice())
  const next: Record<ThemeChoice, ThemeChoice> = { auto: 'light', light: 'dark', dark: 'auto' }
  const Icon = choice === 'auto' ? Monitor : choice === 'light' ? Sun : Moon
  return (
    <button className="icon-btn" title={`Theme: ${choice} (click to change)`} aria-label={`Colour theme: ${choice}`}
      onClick={() => { const n = next[choice]; setThemeChoice(n); setChoice(n) }}>
      <Icon />
    </button>
  )
}

function InboxCount() {
  const { id } = useProfile()
  const a = usePoll((s) => (id ? api.alerts(id, true, s) : Promise.resolve(null)), [id], 60000)
  const n = a.data?.unread ?? 0
  return n > 0 ? <span className="count" aria-label={`${n} unread`}>{n > 99 ? '99+' : n}</span> : null
}

function Sidebar({ onNavigate }: { onNavigate: () => void }) {
  const { profile } = useProfile()
  const item = (to: string, icon: ReactNode, label: string, extra?: ReactNode, end = false) => (
    <NavLink to={to} end={end} onClick={onNavigate}>{icon}<span>{label}</span>{extra}</NavLink>
  )
  return (
    <aside className="sidebar" aria-label="Main">
      <Link to="/" className="sb-brand" onClick={onNavigate}>
        <span className="logo"><Logo /></span>
        <span>Grid Intel<small>Belgian power market</small></span>
      </Link>
      <nav className="sb-nav">
        {item('/', <HomeIcon />, 'Home', null, true)}
        {item('/ask', <MessageSquareText />, 'Ask')}
        {item('/inbox', <InboxIcon />, 'Inbox', <InboxCount />)}
      </nav>
      <div className="sb-section">Market</div>
      <nav className="sb-nav">
        {item('/market', <Activity />, 'Live market')}
        {item('/explore', <LineChart />, 'Explorer')}
        {item('/events', <Zap />, 'Events')}
        {item('/outages', <Factory />, 'Outages')}
        {item('/news', <Newspaper />, 'News')}
      </nav>
      <div className="sb-section">Workspace</div>
      <nav className="sb-nav">
        {item('/me', <SlidersHorizontal />, 'My setup')}
        {item('/admin', <ShieldCheck />, 'Admin')}
      </nav>
      <div className="sb-spacer" />
      <div className="sb-foot">
        <Link to={profile ? '/me' : '/welcome'} className="sb-profile" onClick={onNavigate}>
          <span className="avatar">{profile ? initials(profile.label) : <UserRound />}</span>
          <span className="who"><b>{profile?.label ?? 'No profile yet'}</b><span>{profile ? 'Your setup' : 'Set up in one minute'}</span></span>
        </Link>
        <div className="sb-row"><Heartbeat /><ThemeToggle /></div>
      </div>
    </aside>
  )
}

function Footer() {
  return (
    <footer>
      Data: <a href="https://opendata.elia.be" target="_blank" rel="noreferrer">Elia Open Data</a> (Elia Open Data Licence) ·{' '}
      <a href="https://api.energy-charts.info" target="_blank" rel="noreferrer">Energy-Charts</a> (CC BY 4.0, Bundesnetzagentur | SMARD.de) ·{' '}
      <a href="https://www.regelleistung.net" target="_blank" rel="noreferrer">regelleistung.net</a> FCR results ·{' '}
      <a href="https://transparency.entsoe.eu" target="_blank" rel="noreferrer">ENTSO-E Transparency Platform</a> (outages, neighbours' generation) · RSS feeds of the publishers named on each item.
      Times in Brussels time. Hackathon prototype, not an official Elia product.
    </footer>
  )
}

function Loading() {
  return <div className="thinking-line" style={{ padding: 40 }}><span className="spinner" /> Loading…</div>
}

function Shell() {
  const loc = useLocation()
  const [navOpen, setNavOpen] = useState(false)
  useEffect(() => setNavOpen(false), [loc.pathname])
  const full = loc.pathname.startsWith('/ask')
  return (
    <div className={`app ${navOpen ? 'nav-open' : ''}`}>
      <Sidebar onNavigate={() => setNavOpen(false)} />
      <div className="scrim" onClick={() => setNavOpen(false)} />
      <div className="content">
        <div className="mobilebar">
          <button className="icon-btn" aria-label="Open menu" onClick={() => setNavOpen(true)}><Menu /></button>
          <Link to="/" className="sb-brand"><span className="logo"><Logo /></span><span>Grid Intel</span></Link>
        </div>
        <main className={full ? 'full' : ''}>
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/ask/:id?" element={<Ask />} />
              <Route path="/inbox" element={<Inbox />} />
              <Route path="/market" element={<Live />} />
              <Route path="/live" element={<Navigate to="/market" replace />} />
              <Route path="/explore" element={<Explorer />} />
              <Route path="/events" element={<Events />} />
              <Route path="/events/:id" element={<EventDetail />} />
              <Route path="/outages" element={<Outages />} />
              <Route path="/news" element={<News />} />
              <Route path="/me" element={<ProfilePage />} />
              <Route path="/admin/*" element={<Admin />} />
              <Route path="/review" element={<Navigate to="/admin/labels" replace />} />
              <Route path="/sources" element={<Navigate to="/admin/sources" replace />} />
              <Route path="*" element={<div className="empty-state"><b>Page not found</b><Link to="/">Go home</Link></div>} />
            </Routes>
          </Suspense>
        </main>
        {!full && <Footer />}
      </div>
    </div>
  )
}

export default function App() {
  const id = useProfileId()
  const loc = useLocation()
  const p = usePoll((s) => (id ? api.profile(id, s) : Promise.resolve(null)), [id])
  // A profile deleted elsewhere: forget it, so onboarding starts again.
  useEffect(() => { if (p.error?.includes('not found')) setProfileId(null) }, [p.error])
  const ctx = useMemo(() => ({ id, profile: p.data ?? null, loading: p.loading, refresh: p.refresh }), [id, p.data, p.loading, p.refresh])

  const open = ['/welcome', '/me', '/admin', '/sources'].some((x) => loc.pathname.startsWith(x))
  if (!id && !onboardingSkipped() && !open) return <Navigate to="/welcome" replace />
  return (
    <ProfileContext.Provider value={ctx}>
      <Routes>
        <Route path="/welcome" element={<Welcome />} />
        <Route path="*" element={<Shell />} />
      </Routes>
    </ProfileContext.Provider>
  )
}
