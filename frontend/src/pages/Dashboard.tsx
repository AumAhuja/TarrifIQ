import React from 'react'
import { Link } from 'react-router-dom'
import {
  Globe,
  FileSpreadsheet,
  Database,
  Clock,
  AlertCircle,
  ShieldCheck,
  ArrowRight,
  GitCommitHorizontal,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { COUNTRY_NAMES, StatusBadge, formatTimestamp } from '../components/common/StatusBadge'

export const Dashboard: React.FC = () => {
  const { data: summary, loading, error, reload } = useAsync(() => api.dashboardSummary(), [])
  const { data: countries } = useAsync(() => api.countries(), [])

  if (loading) {
    return <div className="text-slate-400 text-sm py-12">Loading TradeLens intelligence overview...</div>
  }
  if (error || !summary) {
    return (
      <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-rose-300 text-sm">
        Failed to load dashboard: {error}
      </div>
    )
  }

  const kpis = [
    {
      label: 'Countries Supported',
      value: summary.countries_supported,
      sub: `${summary.directional_routes_supported} directional trade routes`,
      icon: Globe,
      accent: 'text-cyan-400',
    },
    {
      label: 'Tariff Records (Current)',
      value: summary.tariff_records_collected,
      sub: `${summary.historical_snapshots_total} total historical snapshots`,
      icon: FileSpreadsheet,
      accent: 'text-blue-400',
    },
    {
      label: 'Data Sources Connected',
      value: `${summary.data_sources_connected} / ${summary.data_sources_total}`,
      sub: `${summary.pending_source_updates} pending / restricted`,
      icon: Database,
      accent: 'text-teal-400',
    },
    {
      label: 'BOM Repository',
      value: summary.boms_count ?? 0,
      sub: `${summary.catalog_components_count ?? 0} catalog parts · ${summary.compliance_analyses_performed} checks`,
      icon: ShieldCheck,
      accent: 'text-cyan-400',
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100 tracking-tight">
            Trade Compliance & Tariff Intelligence
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Official customs tariff collection, FTA legal rule extraction, and deterministic origin verification.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 text-xs text-slate-400 bg-slate-900/90 border border-slate-800 px-3 py-2 rounded-lg">
            <Clock className="w-3.5 h-3.5 text-cyan-400" />
            <span>Last Refresh: {formatTimestamp(summary.last_successful_refresh)}</span>
          </div>
          <button
            onClick={() => void reload()}
            className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium border border-slate-700 transition-colors"
          >
            Refresh Stats
          </button>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map((k) => {
          const Icon = k.icon
          return (
            <div
              key={k.label}
              className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 shadow-sm hover:border-slate-700 transition-colors"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium uppercase tracking-wider text-slate-400">{k.label}</span>
                <Icon className={`w-4 h-4 ${k.accent}`} />
              </div>
              <div className="mt-3 text-2xl font-semibold font-mono text-slate-100">{k.value}</div>
              <div className="mt-1 text-xs text-slate-400">{k.sub}</div>
            </div>
          )
        })}
      </div>

      {/* Supported Jurisdictions */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-semibold text-slate-200 uppercase tracking-wider">
            Supported Customs Jurisdictions (12 Corridors)
          </h2>
          <Link to="/tariffs" className="text-xs text-cyan-400 hover:text-cyan-300 flex items-center gap-1">
            Open Tariff Explorer <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
          {(countries || []).map((c) => (
            <div key={c.iso2} className="rounded-lg bg-slate-900/70 border border-slate-800 p-3.5 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-100 text-sm">{c.name}</span>
                <span className="font-mono text-xs px-1.5 py-0.5 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/20">
                  {c.iso2}
                </span>
              </div>
              <p className="text-xs text-slate-400 line-clamp-2">{c.customs_authority}</p>
              <a
                href={c.primary_source_url}
                target="_blank"
                rel="noreferrer"
                className="inline-block text-[11px] text-blue-400 hover:underline truncate max-w-full"
              >
                {c.primary_source_url}
              </a>
            </div>
          ))}
        </div>
      </div>

      {/* Two-Column Recent Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Recent Compliance Results */}
        <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-slate-200 uppercase tracking-wider">
              Recent Compliance Results
            </h2>
            <Link to="/compliance" className="text-xs text-cyan-400 hover:text-cyan-300 flex items-center gap-1">
              Analyze Route <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          {summary.recent_compliance_results.length === 0 ? (
            <div className="text-xs text-slate-500 py-8 text-center">No compliance analyses recorded yet.</div>
          ) : (
            <div className="space-y-3">
              {summary.recent_compliance_results.map((item) => (
                <Link
                  key={item.analysis_id}
                  to={`/compliance?analysisId=${item.analysis_id}`}
                  className="block rounded-lg bg-slate-900/70 border border-slate-800 hover:border-cyan-500/40 p-3.5 transition-colors"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-medium text-sm text-slate-100 truncate">{item.product_name}</div>
                    <StatusBadge value={item.outcome} />
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                    <span className="font-mono text-slate-300">
                      {COUNTRY_NAMES[item.exporting_country] || item.exporting_country} →{' '}
                      {COUNTRY_NAMES[item.importing_country] || item.importing_country}
                    </span>
                    <span className="font-mono text-cyan-300">HS {item.hs_code}</span>
                    {item.agreement_id && <span className="text-teal-300">{item.agreement_id}</span>}
                  </div>
                  <p className="mt-2 text-xs text-slate-400 line-clamp-2">{item.explanation}</p>
                </Link>
              ))}
            </div>
          )}
        </div>

        {/* Recent Tariff Changes */}
        <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-slate-200 uppercase tracking-wider">
              Recent Tariff Changes & Audit Log
            </h2>
            <Link to="/sources" className="text-xs text-cyan-400 hover:text-cyan-300 flex items-center gap-1">
              Source Monitor <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          {summary.recent_changes.length === 0 ? (
            <div className="rounded-lg bg-slate-900/50 border border-slate-800/80 p-6 text-center space-y-2">
              <GitCommitHorizontal className="w-5 h-5 text-slate-500 mx-auto" />
              <div className="text-xs text-slate-400">
                No rate diffs detected since initial snapshot. Historical snapshots are preserved on every refresh.
              </div>
            </div>
          ) : (
            <div className="space-y-2.5">
              {summary.recent_changes.map((chg) => (
                <div key={chg.id} className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-cyan-300">
                      {chg.importing_country} · HS {chg.hs_code} · {chg.field_changed}
                    </span>
                    <span className="text-slate-500">{formatTimestamp(chg.detected_at)}</span>
                  </div>
                  <div className="mt-1 text-slate-300">
                    <span className="text-rose-300 line-through mr-2">{chg.old_value ?? 'null'}</span>→{' '}
                    <span className="text-teal-300 ml-1">{chg.new_value ?? 'null'}</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {summary.pending_source_updates > 0 && (
            <div className="mt-4 rounded-lg bg-amber-500/10 border border-amber-500/25 p-3 flex items-start gap-2.5 text-xs text-amber-200">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
              <div>
                {summary.pending_source_updates} source(s) require manual schedule upload or verification (e.g.,
                CAPTCHA-gated portals). Inspect in <Link to="/sources" className="underline">Data Sources</Link>.
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
