import React, { useState } from 'react'
import { RefreshCw, ExternalLink, Upload, AlertCircle } from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { StatusBadge, formatTimestamp } from '../components/common/StatusBadge'

export const DataSources: React.FC = () => {
  const { data: sources, loading, reload } = useAsync(() => api.listSources(), [])
  const [refreshingId, setRefreshingId] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<string | null>(null)

  // Manual Official Document Import fallback state (for CAPTCHA-gated portals like China GACC)
  const [docCountry, setDocCountry] = useState('CN')
  const [docSourceName, setDocSourceName] = useState('PRC MOF / GACC Official Tariff Schedule')
  const [docSourceUrl, setDocSourceUrl] = useState('https://www.mof.gov.cn/')

  const handleRefresh = async (sourceId: string) => {
    setRefreshingId(sourceId)
    setFeedback(null)
    try {
      const res = await api.refreshSource(sourceId)
      setFeedback(`Source '${sourceId}' refreshed — status: ${res.status || 'completed'}.`)
      await reload()
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : 'Refresh failed')
    } finally {
      setRefreshingId(null)
    }
  }

  const handleImportSchedule = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setFeedback(null)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('country', docCountry)
      fd.append('source_name', docSourceName)
      fd.append('source_url', docSourceUrl)
      const res = await api.importOfficialDocument(fd)
      setFeedback(`Imported ${res.records_imported} official tariff record(s) for ${res.country} from ${file.name}.`)
      await reload()
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : 'Document import failed')
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-100 tracking-tight">Data Source Monitor</h1>
        <p className="text-sm text-slate-400 mt-1">
          Live connector status, retrieval timestamps, detected document changes, and official schedule import fallback.
        </p>
      </div>

      {feedback && (
        <div className="rounded-lg bg-slate-900 border border-cyan-500/30 px-4 py-3 text-xs text-cyan-200">{feedback}</div>
      )}

      {/* Sources Table */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Registered Government Sources ({sources?.length ?? 0})
          </span>
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">Loading data sources...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/90 text-slate-400 uppercase tracking-wider border-b border-slate-800">
                <tr>
                  <th className="px-4 py-3">Country</th>
                  <th className="px-4 py-3">Source & Official URL</th>
                  <th className="px-4 py-3">Method</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Last Attempted / Successful</th>
                  <th className="px-4 py-3">Records / Changes</th>
                  <th className="px-4 py-3">Error / Access Notes</th>
                  <th className="px-4 py-3">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {(sources || []).map((s) => (
                  <tr key={s.source_id} className="hover:bg-slate-900/50 align-top">
                    <td className="px-4 py-3.5 font-mono text-cyan-300 whitespace-nowrap">{s.country}</td>
                    <td className="px-4 py-3.5 max-w-xs">
                      <div className="font-medium text-slate-100">{s.name}</div>
                      <a
                        href={s.official_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] text-blue-400 hover:underline mt-0.5 break-all"
                      >
                        {s.official_url} <ExternalLink className="w-3 h-3 shrink-0" />
                      </a>
                    </td>
                    <td className="px-4 py-3.5 font-mono text-slate-300 whitespace-nowrap">{s.collection_method}</td>
                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <StatusBadge value={s.status} />
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap text-[11px] text-slate-400">
                      <div>Try: {formatTimestamp(s.last_attempted_at)}</div>
                      <div>OK: {formatTimestamp(s.last_successful_at)}</div>
                    </td>
                    <td className="px-4 py-3.5 font-mono whitespace-nowrap text-slate-200">
                      <div>{s.records_extracted} rec</div>
                      <div className="text-[11px] text-slate-400">{s.changes_detected} chg</div>
                    </td>
                    <td className="px-4 py-3.5 max-w-xs text-[11px]">
                      {s.error_details ? (
                        <div className="flex items-start gap-1.5 text-amber-300">
                          <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                          <span>{s.error_details}</span>
                        </div>
                      ) : (
                        <span className="text-slate-400">{s.notes}</span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <button
                        onClick={() => void handleRefresh(s.source_id)}
                        disabled={refreshingId === s.source_id}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 disabled:opacity-50"
                      >
                        <RefreshCw className={`w-3.5 h-3.5 ${refreshingId === s.source_id ? 'animate-spin' : ''}`} />
                        <span>Refresh</span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Official Document Fallback Workflow */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Official Government Document Ingestion Fallback (CSV / XLSX)
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            When an official portal enforces CAPTCHA or access controls (e.g., PRC GACC query portal), import downloaded
            official tariff schedules here. Records are tagged <span className="font-mono text-blue-300">MANUALLY_IMPORTED</span>.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Country</label>
            <select
              value={docCountry}
              onChange={(e) => setDocCountry(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            >
              <option value="CN">China (CN)</option>
              <option value="IN">India (IN)</option>
              <option value="GB">United Kingdom (GB)</option>
              <option value="US">United States (US)</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Source Title</label>
            <input
              value={docSourceName}
              onChange={(e) => setDocSourceName(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Official Source URL</label>
            <input
              value={docSourceUrl}
              onChange={(e) => setDocSourceUrl(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </div>
          <label className="cursor-pointer inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-slate-950 font-semibold text-sm">
            <Upload className="w-4 h-4" />
            <span>Import Schedule File</span>
            <input type="file" accept=".csv,.xlsx,.xls" onChange={handleImportSchedule} className="hidden" />
          </label>
        </div>
      </div>
    </div>
  )
}
