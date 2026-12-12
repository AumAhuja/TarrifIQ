import React, { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  ShieldCheck,
  FileText,
  Download,
  Play,
  ExternalLink,
  AlertTriangle,
  Globe2,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { COUNTRY_NAMES, StatusBadge, formatTimestamp } from '../components/common/StatusBadge'
import type { ComplianceAnalysis } from '../types'

export const ComplianceReport: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const initialId = searchParams.get('analysisId')

  const requestedBomId = searchParams.get('bomId')

  const { data: analyses, reload: reloadAnalyses } = useAsync(() => api.listAnalyses(), [])
  const { data: boms } = useAsync(() => api.listBoms(undefined, true, true), [])
  const { data: corridors } = useAsync(() => api.listCorridors(), [])

  const [selectedId, setSelectedId] = useState<string>(initialId || '')
  const [active, setActive] = useState<ComplianceAnalysis | null>(null)

  const [exportingCountry, setExportingCountry] = useState('IN')
  const [importingCountry, setImportingCountry] = useState('GB')
  const [hsCode, setHsCode] = useState('')
  const [selectedBomId, setSelectedBomId] = useState(requestedBomId || '')
  const [userClearedBom, setUserClearedBom] = useState(false)
  const [rvcMethod, setRvcMethod] = useState('')
  const [assessmentDate, setAssessmentDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [running, setRunning] = useState(false)
  const [errMsg, setErrMsg] = useState<string | null>(null)
  const [showCorridors, setShowCorridors] = useState(false)

  const { data: agreements } = useAsync(
    () => api.listAgreements(importingCountry, exportingCountry),
    [importingCountry, exportingCountry]
  )

  useEffect(() => {
    if (!boms || boms.length === 0) return
    if (requestedBomId) {
      const target = boms.find((b) => b.bom_id === requestedBomId)
      if (target) {
        setSelectedBomId(target.bom_id)
        if (target.hs_code && target.hs_code !== '000000') setHsCode(target.hs_code)
      }
      return
    }
    if (!userClearedBom && !selectedBomId) {
      const latest = boms[0]
      setSelectedBomId(latest.bom_id)
      if (!hsCode && latest.hs_code && latest.hs_code !== '000000') {
        setHsCode(latest.hs_code)
      }
    }
  }, [boms, requestedBomId, userClearedBom, selectedBomId])

  useEffect(() => {
    if (initialId) {
      setSelectedId(initialId)
    }
  }, [initialId])

  useEffect(() => {
    if (!initialId && analyses && analyses.length > 0 && !selectedId) {
      const complete = analyses.find((a) => a.outcome !== 'INSUFFICIENT_DATA')
      setSelectedId((complete || analyses[0]).analysis_id)
    }
  }, [initialId, analyses, selectedId])

  const selectedBomObj = boms?.find((b) => b.bom_id === selectedBomId)
  const selectedBomMissingInputs =
    selectedBomObj &&
    (selectedBomObj.hs_code === '000000' ||
      !(selectedBomObj.ex_works_price || selectedBomObj.fob_value || selectedBomObj.final_product_value) ||
      selectedBomObj.components.some(
        (c) => c.component_cost === null || c.component_cost === undefined || c.origin_status === 'UNKNOWN'
      ))

  useEffect(() => {
    if (!selectedId) return
    api
      .getAnalysis(selectedId)
      .then((res) => {
        setActive(res)
        if (res.hs_code && res.hs_code !== '000000' && !hsCode) setHsCode(res.hs_code)
        if (res.exporting_country) setExportingCountry(res.exporting_country)
        if (res.importing_country) setImportingCountry(res.importing_country)
        if (res.bom_id && !userClearedBom && !requestedBomId) setSelectedBomId(res.bom_id)
      })
      .catch(() => {})
  }, [selectedId])

  const handleBomSelect = (val: string) => {
    setUserClearedBom(val === '')
    setSelectedBomId(val)
    const found = boms?.find((b) => b.bom_id === val)
    if (found && found.hs_code && found.hs_code !== '000000') {
      setHsCode(found.hs_code)
    }
    if (val && analyses) {
      const matchingAnalysis = analyses.find((a) => a.bom_id === val)
      if (matchingAnalysis) {
        if (initialId) setSearchParams({}, { replace: true })
        setSelectedId(matchingAnalysis.analysis_id)
      }
    }
  }

  const handleAnalyze = async () => {
    const effectiveHs =
      hsCode.trim() || (selectedBomObj?.hs_code && selectedBomObj.hs_code !== '000000' ? selectedBomObj.hs_code : '')
    if (!effectiveHs) {
      setErrMsg('Please enter a valid Product / HS Code (e.g. 850760) before evaluating FTA compliance.')
      return
    }
    setRunning(true)
    setErrMsg(null)
    try {
      const res = await api.analyzeCompliance({
        bom_id: selectedBomId || undefined,
        importing_country: importingCountry,
        exporting_country: exportingCountry,
        hs_code: effectiveHs,
        agreement_id: agreements && agreements.length > 0 ? agreements[0].agreement_id : undefined,
        rvc_method_override: rvcMethod || undefined,
        assessment_date: assessmentDate || undefined,
      })
      if (initialId || requestedBomId) {
        setSearchParams({ analysisId: res.analysis_id }, { replace: true })
      }
      await reloadAnalyses()
      setSelectedId(res.analysis_id)
      setActive(res)
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Compliance check failed')
    } finally {
      setRunning(false)
    }
  }

  const downloadJsonReport = () => {
    if (!active) return
    const blob = new Blob([JSON.stringify(active, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `tradelens-compliance-${active.hs_code}-${active.analysis_id.slice(0, 8)}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100 tracking-tight">
            FTA Compliance Analyzer & Legal Report
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Evaluates all 12 trade corridors: returns ELIGIBLE, NOT_ELIGIBLE, NO_APPLICABLE_FTA, INSUFFICIENT_DATA, or REQUIRES_HUMAN_REVIEW.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowCorridors((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-cyan-300"
          >
            <Globe2 className="w-4 h-4" />
            <span>12-Corridor Matrix</span>
          </button>
          {active && (
            <button
              onClick={downloadJsonReport}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200"
            >
              <Download className="w-4 h-4 text-cyan-400" />
              Export Report (JSON)
            </button>
          )}
        </div>
      </div>

      {/* 12-Corridor Discovery Matrix */}
      {showCorridors && corridors && (
        <div className="rounded-xl bg-[#0f172a] border border-slate-700 p-5 space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            12 Directional Trade Corridors — Agreement & Baseline Treatment
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
            {corridors.map((c) => (
              <button
                key={c.route}
                onClick={() => {
                  setExportingCountry(c.exporting_country)
                  setImportingCountry(c.importing_country)
                }}
                className="text-left rounded-lg bg-slate-900 hover:bg-slate-800/80 border border-slate-800 hover:border-cyan-500/40 p-3 space-y-1 transition-colors"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-slate-100">{c.route}</span>
                  <StatusBadge value={c.has_fta ? 'IN_FORCE' : 'NO_APPLICABLE_FTA'} />
                </div>
                <div className="text-[11px] text-slate-300 truncate">
                  {c.agreement_name || 'No FTA — MFN Duty Applies'}
                </div>
                <div className="text-[11px] text-slate-500">
                  Rules: {c.origin_rules_count} · Sample MFN: {c.sample_mfn_rate || 'Fetch on demand'}
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Input Section */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-4 lg:grid-cols-7 gap-3">
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Exporting Country</label>
            <select
              value={exportingCountry}
              onChange={(e) => setExportingCountry(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            >
              <option value="IN">India (IN)</option>
              <option value="GB">United Kingdom (GB)</option>
              <option value="CN">China (CN)</option>
              <option value="US">United States (US)</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Importing Country</label>
            <select
              value={importingCountry}
              onChange={(e) => setImportingCountry(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            >
              <option value="GB">United Kingdom (GB)</option>
              <option value="IN">India (IN)</option>
              <option value="US">United States (US)</option>
              <option value="CN">China (CN)</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Product / HS Code</label>
            <input
              value={hsCode}
              onChange={(e) => setHsCode(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm font-mono text-cyan-300"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">
              Validated BOMs for FTA ({boms?.length || 0})
            </label>
            <select
              value={selectedBomId}
              onChange={(e) => handleBomSelect(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            >
              <option value="">
                {boms && boms.length === 0
                  ? 'No validated BOMs yet — validate in BOM Analyzer first (or Rule Lookup Only)'
                  : 'No BOM (Rule Lookup Only)'}
              </option>
              {(boms || []).map((b) => (
                <option key={b.bom_id} value={b.bom_id}>
                  [Validated · {b.workflow_state}] {b.product_name} (HS {b.hs_code})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">RVC Formula</label>
            <select
              value={rvcMethod}
              onChange={(e) => setRvcMethod(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            >
              <option value="">Rule Default</option>
              <option value="BUILD_DOWN">Build-Down</option>
              <option value="BUILD_UP">Build-Up</option>
              <option value="NET_COST">Net Cost</option>
              <option value="MAX_NOM">MaxNOM</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Assessment Date</label>
            <input
              type="date"
              value={assessmentDate}
              onChange={(e) => setAssessmentDate(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-2 text-xs font-mono text-slate-100"
            />
          </div>
        </div>

        {((requestedBomId && boms && !boms.some((b) => b.bom_id === requestedBomId)) ||
          (selectedBomObj && selectedBomMissingInputs)) && (
          <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-200">
            <span>
              {requestedBomId && boms && !boms.some((b) => b.bom_id === requestedBomId)
                ? 'Requested BOM has not passed validation in BOM Analyzer (NEEDS_USER_INPUT / VALIDATION_FAILED) and is hidden from FTA evaluation until all required fields are GREEN.'
                : `Selected BOM ${selectedBomObj?.product_name} is missing Finished Product HS, valuation, or verified origins.`}
            </span>
            <button
              onClick={() => navigate(`/bom?bomId=${requestedBomId || selectedBomObj?.bom_id || ''}`)}
              className="px-2.5 py-1 rounded bg-amber-400/20 hover:bg-amber-400/30 border border-amber-400/40 text-amber-100 font-semibold"
            >
              Complete &amp; Validate in BOM Analyzer &rarr;
            </button>
          </div>
        )}

        {/* BOM Quick Controls + Evaluate CTA */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-800/80 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => navigate('/bom')}
              className="px-2.5 py-1.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200"
            >
              Upload / Create / Manage BOMs
            </button>
            <span className="text-slate-400 ml-2">
              Agreement:{' '}
              {agreements && agreements.length > 0 ? (
                <span className="text-teal-300 font-medium">
                  {agreements[0].short_name} ({agreements[0].status})
                </span>
              ) : (
                <span className="text-blue-300">No applicable FTA (MFN applies)</span>
              )}
            </span>
          </div>

          <div className="flex items-center gap-3">
            <select
              value={selectedId}
              onChange={(e) => {
                if (initialId) setSearchParams({}, { replace: true })
                setSelectedId(e.target.value)
              }}
              className="rounded bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 max-w-xs"
            >
              {(analyses || []).map((a) => (
                <option key={a.analysis_id} value={a.analysis_id}>
                  {a.product_name} · {a.exporting_country}→{a.importing_country} · HS {a.hs_code} · {a.outcome}
                </option>
              ))}
            </select>
            <button
              onClick={() => void handleAnalyze()}
              disabled={running}
              className="inline-flex items-center gap-2 px-5 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-slate-950 font-semibold text-sm transition-colors"
            >
              <Play className="w-4 h-4" />
              <span>{running ? 'Evaluating...' : 'Evaluate FTA'}</span>
            </button>
          </div>
        </div>

        {errMsg && <div className="text-xs text-rose-300">{errMsg}</div>}
      </div>

      {/* Detailed Traceable Report */}
      {active && (
        <div className="space-y-6">
          <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-6 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2 text-xs text-slate-400 uppercase tracking-wider">
                  <ShieldCheck className="w-4 h-4 text-cyan-400" />
                  <span>Traceable Compliance Determination</span>
                </div>
                <h2 className="text-xl font-semibold text-slate-100 mt-1">{active.product_name}</h2>
                <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                  <span className="font-mono text-slate-200">
                    {COUNTRY_NAMES[active.exporting_country] || active.exporting_country} →{' '}
                    {COUNTRY_NAMES[active.importing_country] || active.importing_country}
                  </span>
                  <span className="font-mono text-cyan-300">HS {active.hs_code}</span>
                  <span>Agreement: {active.agreement_id || 'None (MFN Applies)'}</span>
                  {active.assessment_date && <span>Date: {active.assessment_date}</span>}
                  <span>Analyzed: {formatTimestamp(active.created_at)}</span>
                </div>
              </div>
              <StatusBadge value={active.outcome} className="text-xs px-3 py-1" />
            </div>

            <p className="text-sm text-slate-200 leading-relaxed bg-slate-900/70 border border-slate-800 rounded-lg p-4">
              {active.explanation}
            </p>

            {active.missing_information && active.missing_information.length > 0 && (
              <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-4 text-xs text-amber-200 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4 text-amber-400" />
                    Missing Information Preventing Definitive Clearance
                  </div>
                  {active.bom_id && (
                    <button
                      onClick={() => navigate(`/bom?bomId=${active.bom_id}`)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-400/20 hover:bg-amber-400/30 border border-amber-400/40 text-amber-100 font-semibold transition-colors"
                    >
                      Complete Missing BOM Data &amp; Re-Run &rarr;
                    </button>
                  )}
                </div>
                <p className="text-[11px] text-amber-200/80">
                  TradeLens strictly withholds fabricated commercial values on empirical research BOMs (such as Figshare disassembly datasets that measure physical mass only). Supply commercial costs, Ex-Works/FOB price, and verified Countries of Origin in BOM Analyzer to calculate deterministic RVC and Tariff Shift.
                </p>
                <ul className="list-disc list-inside space-y-0.5">
                  {active.missing_information.map((m, i) => (
                    <li key={i}>{m}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {/* Tariff Comparison & Rule Applied */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
              <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                Destination Import Tariff & Origin Export Treatment
              </h3>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-3.5">
                  <div className="text-slate-400">MFN Import Duty ({active.importing_country})</div>
                  <div className="mt-1 text-xl font-mono font-semibold text-slate-100">
                    {active.tariff_comparison?.mfn_rate_text ??
                      (active.tariff_comparison?.mfn_rate !== null &&
                      active.tariff_comparison?.mfn_rate !== undefined
                        ? `${active.tariff_comparison.mfn_rate}%`
                        : 'Not retrieved')}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500 truncate">
                    {active.tariff_comparison?.mfn_source || 'Trigger Fetch Live Rate in Tariff Explorer'}
                  </div>
                  {active.tariff_comparison?.vat_or_gst_text && (
                    <div className="mt-1 text-[11px] text-amber-300">
                      VAT / IGST: {active.tariff_comparison.vat_or_gst_text}
                    </div>
                  )}
                </div>
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-3.5">
                  <div className="text-slate-400">Preferential FTA Duty</div>
                  <div className="mt-1 text-xl font-mono font-semibold text-teal-300">
                    {active.tariff_comparison?.preferential_rate_text ??
                      (active.tariff_comparison?.preferential_rate !== null &&
                      active.tariff_comparison?.preferential_rate !== undefined
                        ? `${active.tariff_comparison.preferential_rate}%`
                        : 'N/A')}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    {active.tariff_comparison?.staging_category || (active.agreement_id ? 'Under FTA schedule' : 'No FTA')}
                  </div>
                </div>
              </div>
              {active.tariff_comparison?.additional_measures &&
                active.tariff_comparison.additional_measures.length > 0 && (
                  <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 text-[11px] text-slate-300 space-y-1">
                    <div className="font-semibold text-slate-400 uppercase">Additional Measures / Trade Remedies</div>
                    {active.tariff_comparison.additional_measures.slice(0, 4).map((m: any, idx: number) => (
                      <div key={idx}>
                        • {m.measure_type}: <span className="font-mono text-amber-300">{m.rate_text || m.notes}</span>
                      </div>
                    ))}
                  </div>
                )}
            </div>

            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
              <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                Product-Specific Rule Applied
              </h3>
              <div className="rounded-lg bg-slate-900 border border-slate-800 p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-cyan-300">{active.rule_applied_id || 'No Rule Applicable'}</span>
                  {active.citations?.[0]?.verification_status && (
                    <StatusBadge value={active.citations[0].verification_status} />
                  )}
                </div>
                <div className="text-sm font-mono text-slate-100">{active.rule_summary}</div>
                {active.citations?.[0] && (
                  <div className="text-[11px] text-slate-400 pt-1 border-t border-slate-800 space-y-0.5">
                    <div>
                      Source: {active.citations[0].source_document}
                      {active.citations[0].annex_reference ? ` · ${active.citations[0].annex_reference}` : ''}
                      {active.citations[0].page_number ? ` (p. ${active.citations[0].page_number})` : ''}
                    </div>
                    {active.citations[0].source_url && (
                      <a
                        href={active.citations[0].source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-blue-400 hover:underline"
                      >
                        View Official Source <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* RVC & Tariff Shift */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                  Qualifying Value Content (RVC / QVC)
                </h3>
                {active.rvc_result?.status && <StatusBadge value={active.rvc_result.status} />}
              </div>
              {active.rvc_result?.applicable ? (
                <div className="space-y-2 text-xs">
                  <div className="grid grid-cols-3 gap-2">
                    <div className="rounded bg-slate-900 border border-slate-800 p-3">
                      <div className="text-slate-400">Calculated</div>
                      <div className="text-lg font-mono text-cyan-300 mt-0.5">
                        {active.rvc_result.calculated_pct !== null && active.rvc_result.calculated_pct !== undefined
                          ? `${active.rvc_result.calculated_pct}%`
                          : 'N/A'}
                      </div>
                    </div>
                    <div className="rounded bg-slate-900 border border-slate-800 p-3">
                      <div className="text-slate-400">Threshold</div>
                      <div className="text-lg font-mono text-slate-200 mt-0.5">{active.rvc_result.threshold_pct}%</div>
                    </div>
                    <div className="rounded bg-slate-900 border border-slate-800 p-3">
                      <div className="text-slate-400">Method</div>
                      <div className="text-sm font-mono text-slate-200 mt-1">{active.rvc_result.method}</div>
                    </div>
                  </div>
                  {active.rvc_result.formula && (
                    <div className="rounded bg-slate-900 border border-slate-800 p-3 font-mono text-[11px] text-slate-300">
                      {active.rvc_result.formula}
                    </div>
                  )}
                  <p className="text-slate-400">{active.rvc_result.explanation}</p>
                </div>
              ) : (
                <div className="text-xs text-slate-500">
                  {active.rvc_result?.explanation || 'RVC calculation not required for this route/rule.'}
                </div>
              )}
            </div>

            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
                  Tariff Classification Shift ({active.tariff_shift_result?.level || 'N/A'})
                </h3>
                {active.tariff_shift_result?.status && <StatusBadge value={active.tariff_shift_result.status} />}
              </div>
              {active.tariff_shift_result?.component_checks &&
              active.tariff_shift_result.component_checks.length > 0 ? (
                <div className="space-y-2 text-xs">
                  {active.tariff_shift_result.component_checks.map((cc: any, idx: number) => (
                    <div
                      key={idx}
                      className="rounded-lg bg-slate-900 border border-slate-800 p-2.5 flex items-start justify-between gap-3"
                    >
                      <div>
                        <div className="font-medium text-slate-200">
                          {cc.component_name}{' '}
                          <span className="font-mono text-cyan-300">({cc.hs_code || 'No HS'})</span>
                        </div>
                        <div className="text-slate-400 mt-0.5">{cc.reason}</div>
                      </div>
                      <StatusBadge
                        value={
                          cc.shift_satisfied === true
                            ? 'PASS'
                            : cc.shift_satisfied === false
                            ? 'FAIL'
                            : 'UNKNOWN'
                        }
                      />
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-slate-500">
                  {active.tariff_shift_result?.explanation || 'Tariff shift check not applicable.'}
                </div>
              )}
            </div>
          </div>

          <div className="rounded-lg bg-slate-900/70 border border-slate-800 p-3.5 flex items-center gap-2.5 text-xs text-slate-400">
            <FileText className="w-4 h-4 text-slate-500 shrink-0" />
            <span>{active.legal_disclaimer}</span>
          </div>
        </div>
      )}
    </div>
  )
}
