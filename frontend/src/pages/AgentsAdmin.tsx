/* Specialist agents: the same hosted model with the same tools, differing only in name and specialty (role prompt).
   Seven are built in; colleagues add their own here, and can switch any off. Laya picks which ones look at a change. */
import { useState } from 'react'
import { Bot, Plus, SquarePen, Trash2 } from 'lucide-react'
import { api, type Agent, type AgentIn } from '../api'
import { Badge, Card, ErrorNote } from '../components/ui'
import { usePoll } from '../hooks'

function AgentForm({ init, categories, onSave, onCancel }: { init?: Agent; categories: string[]; onSave: (a: AgentIn) => Promise<void>; onCancel: () => void }) {
  const [name, setName] = useState(init?.name ?? '')
  const [specialty, setSpecialty] = useState(init?.specialty ?? '')
  const [focus, setFocus] = useState<string[]>(init?.focus ?? [])
  const [enabled, setEnabled] = useState(init?.enabled ?? true)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setBusy(true); setErr(null)
    try { await onSave({ name, specialty, focus, enabled }) } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <div className="agent-form">
      <label className="field"><span>Name (a role, not a person)</span>
        <input className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="e.g. Gas-to-power analyst" /></label>
      <label className="field"><span>Specialty: what this agent knows and looks for. This is its whole role prompt.</span>
        <textarea className="input" rows={4} value={specialty} maxLength={1200} onChange={(e) => setSpecialty(e.target.value)}
          placeholder="e.g. Gas-fired generation in Belgium and its neighbours, spark spreads, and how gas plant outages and dispatch move day-ahead and imbalance prices." /></label>
      <div className="field"><span>Graph categories it covers (used when Laya is off)</span>
        <div className="chip-row">{categories.map((c) => (
          <span key={c} role="button" tabIndex={0} className={`chip ${focus.includes(c) ? 'on' : ''}`}
            onClick={() => setFocus(focus.includes(c) ? focus.filter((x) => x !== c) : [...focus, c])}>{c}</span>
        ))}</div>
      </div>
      <label className="check"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> On: Laya may pick this agent</label>
      {err && <p className="small warn-line">{err}</p>}
      <div className="toolbar">
        <button className="btn primary tiny" disabled={busy || name.trim().length < 2 || specialty.trim().length < 20} onClick={submit}>Save</button>
        <button className="btn tiny" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  )
}

export default function AgentsAdmin() {
  const r = usePoll((s) => api.agents(s), [])
  const [editing, setEditing] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const cats = r.data?.categories ?? []
  const toggle = async (a: Agent) => { await api.updateAgent(a.id, { name: a.name, specialty: a.specialty, focus: a.focus, enabled: !a.enabled }); r.refresh() }
  const remove = async (a: Agent) => { if (window.confirm(`Delete the agent “${a.name}”?`)) { await api.deleteAgent(a.id); r.refresh() } }
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Specialist agents</h1>
          <p>When Laya finds a change important, it sends it to up to three specialists, each with the statistics and plots that suit its field. They read them, may ask for more data, and write an interpretation with sources; a lead agent then concludes. All agents are the same model with the same read-only tools: they differ only in their specialty. Add a specialist for your own field below.</p>
        </div>
        <button className="btn primary" onClick={() => { setAdding(true); setEditing(null) }}><Plus /> Add an agent</button>
      </div>
      <ErrorNote error={r.error} />
      {adding && (
        <Card title="New agent"><AgentForm categories={cats} onCancel={() => setAdding(false)}
          onSave={async (a) => { await api.createAgent(a); setAdding(false); r.refresh() }} /></Card>
      )}
      <div className="agent-grid">
        {r.data?.items.map((a) => (
          <Card key={a.id} title={<><Bot /> {a.name}</>} right={<span className="toolbar">
            {a.builtin ? <Badge kind="neutral">Built in</Badge> : <Badge kind="good">Added</Badge>}
            {!a.enabled && <Badge kind="warning">Off</Badge>}</span>}>
            {editing === a.id ? (
              <AgentForm init={a} categories={cats} onCancel={() => setEditing(null)}
                onSave={async (x) => { await api.updateAgent(a.id, x); setEditing(null); r.refresh() }} />
            ) : (
              <>
                <p className="small">{a.specialty}</p>
                {a.focus.length > 0 && <div className="chip-row">{a.focus.map((f) => <span key={f} className="chip">{f}</span>)}</div>}
                <div className="toolbar" style={{ marginTop: 8 }}>
                  <span className="mono small muted">{a.id}</span>
                  <button className="btn tiny" onClick={() => { setEditing(a.id); setAdding(false) }}><SquarePen /> Edit</button>
                  <button className="btn tiny" onClick={() => toggle(a)}>{a.enabled ? 'Switch off' : 'Switch on'}</button>
                  {!a.builtin && <button className="btn tiny ghost" onClick={() => remove(a)}><Trash2 /> Delete</button>}
                </div>
              </>
            )}
          </Card>
        ))}
      </div>
    </>
  )
}
