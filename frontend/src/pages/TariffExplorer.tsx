import React, { useState } from 'react'
import { Search, RefreshCw, ExternalLink, History, ShieldAlert } from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { StatusBadge, formatTimestamp } from '../components/common/StatusBadge'
import type { TariffChangeLog, TariffRecord } from '../types'

const COUNTRY_OPTIONS = [
  { code: '', label: 'All Countries' },
  { code: 'GB', label: 'United Kingdom (GB)' },
  { code: 'IN', label: 'India (IN)' },
  { code: 'US', label: 'United States (US)' },
  { code: 'CN', label: 'China (CN)' },
]

export const TariffExplorer: React.FC = () => {
  const [importingCountry, setImportingCountry] = useState('')
  const [exportingCountry, setExportingCountry] = useState('')
  const [hsCode, setHsCode] = useState('')
  const [queryText, setQueryText] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [refreshMsg, setRefreshMsg] = useState<string | null>(null)
  const [historyModal, setHistoryModal] = useState<{
    hs: string
    snapshots: TariffRecord[]
    changes: TariffChangeLog[]
  } | null>(null)

  const { data: records, loading, error, reload } = useAsync(
    () =>
      api.searchTariffs({
        importing_country: importingCountry || undefined,
        exporting_country: exportingCountry || undefined,
        hs_code: hsCode || undefined,
        query: queryText || undefined,
      }),
    [importingCountry, exportingCountry, hsCode, queryText]
  )

  const handleLiveFetch = async () => {
    if (!importingCountry || !hsCode.trim()) {
      setRefreshMsg('Select an Importing Country and enter an HS code (e.g. 850760) to run a live source fetch.')
      return
    }
    setRefreshing(true)
    setRefreshMsg(null)
    try {
      const res = await api.refreshTariff({
        importing_country: importingCountry,
        exporting_country: exportingCountry || undefined,
        hs_code: hsCode.trim(),
        live_fetch: true,
      })
      if (res.success) {
        setRefreshMsg(
          `Live retrieval succeeded via ${res.source_id}: ${res.records_saved} record(s) saved, ${res.changes_detected} change(s) detected.`
        )
      } else {
        setRefreshMsg(`Source ${res.source_id} returned status ${res.status}: ${res.error_message || 'No records retrieved.'}`)
      }
      await reload()
    } catch (err) {
      setRefreshMsg(err instanceof Error ? err.message : 'Live fetch failed')
    } finally {
      setRefreshing(false)
    }
  }

  const openHistory = async (hs: string, imp: string) => {
    try {
      const h = await api.tariffHistory(hs, imp)
      setHistoryModal({ hs, ...h })
    } catch {
      // ignore
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-100 tracking-tight">Tariff Explorer</h1>
        <p className="text-sm text-slate-400 mt-1">
          Inspect applied MFN duties, preferential FTA rates, additional customs measures, and official provenance.
        </p>
      </div>

      {/* Filters & Live Fetch Bar */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wider text-slate-400 mb-1.5">
              Importing Country
            </label>
            <select
              value={importingCountry}
              onChange={(e) => setImportingCountry(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
            >
              {COUNTRY_OPTIONS.map((o) => (
                <option key={o.code} value={o.code}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wider text-slate-400 mb-1.5">
              Exporting / Origin
            </label>
            <select
              value={exportingCountry}
              onChange={(e) => setExportingCountry(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
            >
              {COUNTRY_OPTIONS.map((o) => (
                <option key={o.code} value={o.code}>
                  {o.code === '' ? 'Any Origin' : o.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wider text-slate-400 mb-1.5">
              HS / CTH Code
            </label>
            <input
              type="text"
              value={hsCode}
              onChange={(e) => setHsCode(e.target.value)}
              placeholder="e.g. 850760"
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm font-mono text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>

          <div>
            <label className="block text-[11px] font-medium uppercase tracking-wider text-slate-400 mb-1.5">
              Product Description
            </label>
            <div className="relative">
              <Search className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
              <input
                type="text"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                placeholder="Lithium-ion, battery..."
                className="w-full rounded-lg bg-slate-900 border border-slate-700 pl-9 pr-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>
          </div>

          <div className="flex items-end">
            <button
              onClick={() => void handleLiveFetch()}
              disabled={refreshing}
              className="w-full flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-slate-950 font-semibold text-sm transition-colors"
            >
              <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
              <span>{refreshing ? 'Fetching Live...' : 'Fetch Live Rate'}</span>
            </button>
          </div>
        </div>

        {refreshMsg && (
          <div className="rounded-lg bg-slate-900 border border-cyan-500/30 px-3.5 py-2.5 text-xs text-cyan-200">
            {refreshMsg}
          </div>
        )}
      </div>

      {/* Results Table */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Normalized Tariff Records ({records?.length ?? 0})
          </span>
          <span className="text-[11px] text-slate-500">Null values indicate unverified/unavailable rates (never zero-filled)</span>
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">Querying tariff records...</div>
        ) : error ? (
          <div className="p-6 text-sm text-rose-300">{error}</div>
        ) : !records || records.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <ShieldAlert className="w-6 h-6 text-slate-500 mx-auto" />
            <div className="text-sm text-slate-300">No stored tariff records match these filters.</div>
            <div className="text-xs text-slate-500">
              Select an Importing Country and HS code, then click <strong>Fetch Live Rate</strong> to query the official portal.
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/90 text-slate-400 uppercase tracking-wider border-b border-slate-800">
                <tr>
                  <th className="px-4 py-3">Route</th>
                  <th className="px-4 py-3">HS Code</th>
                  <th className="px-4 py-3">Product Description</th>
                  <th className="px-4 py-3">Duty Type / Scope</th>
                  <th className="px-4 py-3">MFN Duty</th>
                  <th className="px-4 py-3">Preferential Duty</th>
                  <th className="px-4 py-3">Additional Measures</th>
                  <th className="px-4 py-3">Effective / Retrieved</th>
                  <th className="px-4 py-3">Source & Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {records.map((r) => (
                  <tr key={r.record_id} className="hover:bg-slate-900/50 align-top">
                    <td className="px-4 py-3.5 font-mono text-slate-200 whitespace-nowrap">
                      {r.exporting_country || 'ANY'} → {r.importing_country}
                    </td>
                    <td className="px-4 py-3.5 font-mono text-cyan-300 whitespace-nowrap">
                      <div>{r.hs_code}</div>
                      <div className="text-[10px] text-slate-500">{r.hs_nomenclature_version}</div>
                    </td>
                    <td className="px-4 py-3.5 max-w-xs">
                      <div className="text-slate-200">{r.product_description}</div>
                      {r.raw_product_description && (
                        <div className="text-[11px] text-slate-400 mt-1">{r.raw_product_description}</div>
                      )}
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <div className="text-slate-200 font-medium">{r.duty_type.replace(/_/g, ' ')}</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        {r.duty_scope} · {r.tariff_basis}
                      </div>
                    </td>
                    <td className="px-4 py-3.5 font-mono text-slate-100 whitespace-nowrap">
                      {r.mfn_rate_text ?? (r.mfn_rate !== null && r.mfn_rate !== undefined ? `${r.mfn_rate}%` : 'null')}
                    </td>
                    <td className="px-4 py-3.5 font-mono whitespace-nowrap">
                      {r.preferential_rate_text || r.preferential_rate !== null && r.preferential_rate !== undefined ? (
                        <div>
                          <span className="text-teal-300">
                            {r.preferential_rate_text ?? `${r.preferential_rate}%`}
                          </span>
                          {r.agreement_id && <div className="text-[10px] text-cyan-400">{r.agreement_id}</div>}
                        </div>
                      ) : (
                        <span className="text-slate-500">None / N/A</span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 max-w-xs">
                      {r.additional_duties_or_measures && r.additional_duties_or_measures.length > 0 ? (
                        <ul className="space-y-1">
                          {r.additional_duties_or_measures.slice(0, 3).map((m, idx) => (
                            <li key={idx} className="text-[11px] text-slate-300">
                              <span className="text-slate-400">{m.measure_type}:</span>{' '}
                              <span className="font-mono text-amber-300">{m.rate_text || 'See note'}</span>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap text-[11px] text-slate-400">
                      <div>Eff: {r.effective_from || 'Not stated'}</div>
                      <div>Ret: {formatTimestamp(r.retrieved_at)}</div>
                      <button
                        onClick={() => void openHistory(r.hs_code, r.importing_country)}
                        className="mt-1 inline-flex items-center gap-1 text-cyan-400 hover:text-cyan-300"
                      >
                        <History className="w-3 h-3" /> History
                      </button>
                    </td>
                    <td className="px-4 py-3.5 space-y-1.5">
                      <StatusBadge value={r.verification_status} />
                      <div className="text-[11px] text-slate-300">{r.source_name}</div>
                      <a
                        href={r.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] text-blue-400 hover:underline"
                      >
                        Official Source <ExternalLink className="w-3 h-3" />
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Historical Snapshots Modal */}
      {historyModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="bg-[#0f172a] border border-slate-700 rounded-xl max-w-3xl w-full max-h-[80vh] overflow-y-auto p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-100">
                Historical Snapshots — HS <span className="font-mono text-cyan-300">{historyModal.hs}</span>
              </h3>
              <button
                onClick={() => setHistoryModal(null)}
                className="text-xs px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700"
              >
                Close
              </button>
            </div>
            <div className="space-y-2">
              {historyModal.snapshots.map((s) => (
                <div key={s.record_id} className="rounded-lg bg-slate-900 border border-slate-800 p-3 text-xs flex justify-between gap-4">
                  <div>
                    <div className="font-mono text-slate-200">
                      {s.duty_type} · MFN: {s.mfn_rate_text ?? 'null'} · Pref: {s.preferential_rate_text ?? 'null'}
                    </div>
                    <div className="text-slate-400 mt-0.5">
                      Retrieved: {formatTimestamp(s.retrieved_at)} · Eff: {s.effective_from || 'N/A'}
                    </div>
                  </div>
                  <StatusBadge value={s.is_current ? 'CURRENT' : 'CACHED_OFFICIAL'} />
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
