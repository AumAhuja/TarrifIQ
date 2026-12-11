import React from 'react'
import { NavLink } from 'react-router-dom'
import {
  LayoutDashboard,
  Search,
  Layers,
  ShieldCheck,
  Share2,
  Database,
  Globe2,
  AlertTriangle,
} from 'lucide-react'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/tariffs', label: 'Tariff Explorer', icon: Search },
  { to: '/bom', label: 'BOM Analyzer', icon: Layers },
  { to: '/compliance', label: 'FTA & Compliance', icon: ShieldCheck },
  { to: '/graph', label: 'Knowledge Graph', icon: Share2 },
  { to: '/sources', label: 'Data Sources', icon: Database },
]

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { data: health } = useAsync(() => api.health(), [])

  return (
    <div className="min-h-screen flex bg-[#090e1a] text-slate-100">
      {/* Sidebar */}
      <aside className="w-64 shrink-0 border-r border-slate-800/80 bg-[#0c1222] flex flex-col">
        <div className="px-5 py-5 border-b border-slate-800/80 flex items-center gap-3">
          <div className="h-9 w-9 rounded-lg bg-cyan-500/15 border border-cyan-500/30 flex items-center justify-center text-cyan-400">
            <Globe2 className="w-5 h-5" />
          </div>
          <div>
            <div className="font-semibold tracking-tight text-slate-100 text-base">TradeLens</div>
            <div className="text-[11px] text-slate-400 tracking-wide uppercase">Tariff & FTA Intelligence</div>
          </div>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-cyan-500/12 text-cyan-300 border border-cyan-500/25'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50 border border-transparent'
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            )
          })}
        </nav>

        <div className="p-4 border-t border-slate-800/80 space-y-2.5 text-xs">
          <div className="rounded-lg bg-slate-900/80 border border-slate-800 p-3 space-y-1.5">
            <div className="flex items-center justify-between text-slate-400">
              <span>Relational DB</span>
              <span className="font-mono text-cyan-300">{health?.database_dialect || 'connecting...'}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>Graph Engine</span>
              <span className="font-mono text-teal-300">{health?.graph_backend || '...'}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>Active Tariffs</span>
              <span className="font-mono text-slate-200">{health?.current_tariff_records ?? '—'}</span>
            </div>
          </div>
          <div className="flex items-start gap-2 text-[11px] text-slate-500 leading-relaxed">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-amber-500/80" />
            <span>Compliance output is informational only and does not constitute formal legal advice.</span>
          </div>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="h-14 border-b border-slate-800/80 bg-[#0c1222]/70 backdrop-blur px-6 flex items-center justify-between">
          <div className="flex items-center gap-3 text-xs text-slate-400">
            <span className="px-2 py-0.5 rounded bg-slate-800/90 text-slate-300 font-medium">IN · CN · GB · US</span>
            <span>12 Directional Trade Corridors · Official Source Provenance Enforced</span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span
              className={`inline-block h-2 w-2 rounded-full ${
                health?.status === 'healthy' ? 'bg-teal-400' : 'bg-amber-400'
              }`}
            />
            <span className="text-slate-300">{health?.status === 'healthy' ? 'API Online' : 'Connecting'}</span>
          </div>
        </header>

        <main className="flex-1 p-6 max-w-[1440px] w-full mx-auto">{children}</main>
      </div>
    </div>
  )
}
