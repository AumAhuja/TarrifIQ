import React, { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Upload,
  Download,
  FileSpreadsheet,
  Plus,
  Trash2,
  AlertTriangle,
  Play,
  CheckCircle2,
  RefreshCw,
  FileBadge,
  ShieldAlert,
  Columns,
  Search,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { StatusBadge } from '../components/common/StatusBadge'
import type {
  BOM,
  BOMComponent,
  BOMRequirementProfile,
  BOMValidationCell,
  BOMValidationReport,
  BOMWorkflowState,
  ColumnMappingEntry,
} from '../types'

const CANONICAL_TARGET_OPTIONS = [
  ['component_name', 'Component Name'],
  ['mpn', 'MPN / Part Number'],
  ['description', 'Description'],
  ['quantity', 'Quantity'],
  ['unit', 'Unit of Measure'],
  ['unit_price', 'Unit Price / Cost'],
  ['component_cost', 'Total Line Cost'],
  ['currency', 'Currency'],
  ['country_of_origin', 'Declared Country of Origin'],
  ['origin_country_code', 'Origin Country Code (ISO)'],
  ['origin_status', 'Origin Status'],
  ['supplier_name', 'Supplier Name'],
  ['supplier_country', 'Supplier Country'],
  ['manufacturer', 'Manufacturer'],
  ['hs_code', 'HS Code'],
  ['hs_version', 'HS Version'],
  ['manufacturing_process', 'Manufacturing Process'],
  ['component_mass', 'Component Mass'],
  ['evidence_reference', 'Evidence Reference'],
  ['extra_attribute', 'Preserve as Custom Column'],
] as const

type ValidationFilter = 'ALL' | 'MISSING_REQUIRED' | 'OPTIONAL_MISSING' | 'VALID'

export const BOMAnalyzer: React.FC = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const requestedBomId = searchParams.get('bomId')

  const { data: userBoms, reload: reloadUserBoms } = useAsync(() => api.listBoms(undefined, true), [])

  // Context parameters (no EV battery assumption or hardcoded default BOM)
  const [exportingCountry, setExportingCountry] = useState('IN')
  const [importingCountry, setImportingCountry] = useState('GB')
  const [productName, setProductName] = useState('')
  const [hsCode, setHsCode] = useState('')
  const [rvcMethod, setRvcMethod] = useState('')
  const [exWorksPrice, setExWorksPrice] = useState<string>('')
  const [currency, setCurrency] = useState('USD')

  // Active uploaded / created user BOM state
  const [selectedBomId, setSelectedBomId] = useState<string>('')
  const [activeBom, setActiveBom] = useState<BOM | null>(null)
  const [workflowState, setWorkflowState] = useState<BOMWorkflowState>('PENDING_UPLOAD')
  const [validationReport, setValidationReport] = useState<BOMValidationReport | null>(null)
  const [reqProfile, setReqProfile] = useState<BOMRequirementProfile | null>(null)

  const [components, setComponents] = useState<BOMComponent[]>([])
  const [mappingDraft, setMappingDraft] = useState<Record<string, string>>({})
  const [showMappingEditor, setShowMappingEditor] = useState(true)
  const [filterMode, setFilterMode] = useState<ValidationFilter>('ALL')
  const [dragActive, setDragActive] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<number>(0)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [manageMode, setManageMode] = useState(false)
  const [showFormatGuide, setShowFormatGuide] = useState(true)

  const handleDownloadTemplateCsv = () => {
    const csv = [
      'Component Name,MPN,HS Code,HS Version,Quantity,Unit,Unit Price,Total Line Cost,Currency,Declared Country of Origin,Origin Country Code,Origin Status,Supplier Name,Supplier Country,Manufacturer,Manufacturing Process,Evidence Reference',
      'Lithium-ion cell 21700 5000mAh,INR21700-50E,850760,HS_2022,100,pcs,4.20,,USD,China,CN,DECLARED,EVE Energy Co,CN,EVE Energy,Electrode coating & cell winding,Supplier CoO #EV-2026-01',
      'Battery Management System PCB,BMS-48V-R3,853710,HS_2022,1,pcs,45.00,,USD,India,IN,DECLARED,Tata Autocomp,IN,Tata Autocomp,SMT PCB assembly & firmware calibration,Indian CoO Decl #TA-2026-09',
    ].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'TradeLens_BOM_Template.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  // Origin Evidence upload
  const { data: certificates, reload: reloadCerts } = useAsync(
    () => api.listEvidence(selectedBomId || undefined),
    [selectedBomId]
  )
  const [certDocName, setCertDocName] = useState('Supplier Origin Declaration')
  const [certType, setCertType] = useState('SUPPLIER_DECLARATION')
  const [certIssuer, setCertIssuer] = useState('Manufacturer Quality Dept')
  const [certCountry, setCertCountry] = useState('IN')

  // Dynamically load mandatory vs conditional vs optional field requirements from corridor/HS/FTA/rule
  useEffect(() => {
    let cancelled = false
    api
      .getBomRequirements({
        exporting_country: exportingCountry,
        importing_country: importingCountry,
        hs_code: hsCode,
        rvc_method_override: rvcMethod || undefined,
      })
      .then((res) => {
        if (!cancelled) setReqProfile(res)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [exportingCountry, importingCountry, hsCode, rvcMethod])

  const loadBomIntoWorkspace = (bom: BOM, reportOverride?: BOMValidationReport | null) => {
    setSelectedBomId(bom.bom_id)
    setActiveBom(bom)
    setProductName(bom.product_name || '')
    setHsCode(bom.hs_code === '000000' ? '' : bom.hs_code || '')
    const val = bom.ex_works_price ?? bom.fob_value ?? bom.final_product_value ?? null
    setExWorksPrice(val !== null && val !== undefined ? String(val) : '')
    setCurrency(bom.currency || 'USD')
    setComponents(bom.components || [])
    const colMap = bom.column_mapping_json || {}
    const nextMap: Record<string, string> = {}
    Object.entries(colMap).forEach(([h, meta]) => {
      nextMap[h] = (meta as ColumnMappingEntry).target_field || 'extra_attribute'
    })
    setMappingDraft(nextMap)
    const rep = reportOverride || bom.validation_report_json || null
    setValidationReport(rep)
    setWorkflowState((rep?.workflow_state || bom.workflow_state || 'NEEDS_USER_INPUT') as BOMWorkflowState)
  }

  // Auto-load requested ?bomId=... or most recent user-uploaded BOM when available
  useEffect(() => {
    if (requestedBomId) {
      if (requestedBomId === selectedBomId) return
      api
        .getBom(requestedBomId)
        .then((bom) => {
          loadBomIntoWorkspace(bom)
          return api.validateBom(bom.bom_id, {
            exporting_country: exportingCountry,
            importing_country: importingCountry,
            hs_code: bom.hs_code,
            rvc_method_override: rvcMethod || undefined,
          })
        })
        .then((res) => loadBomIntoWorkspace(res.bom, res.validation_report))
        .catch((err) => setErrorMsg(err instanceof Error ? err.message : 'Failed to load requested BOM'))
      return
    }
    if (!selectedBomId && userBoms && userBoms.length > 0) {
      loadBomIntoWorkspace(userBoms[0])
    }
  }, [requestedBomId, userBoms])

  const [replaceActiveOnUpload, setReplaceActiveOnUpload] = useState(false)

  const processUploadFile = async (file: File) => {
    setBusy(true)
    setErrorMsg(null)
    setMessage(null)
    setWorkflowState('ANALYZING')
    setUploadProgress(35)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const isNewDistinctFile =
        !replaceActiveOnUpload &&
        activeBom &&
        (activeBom.original_filename || '').toLowerCase() !== file.name.toLowerCase()
      const nameUnchangedFromPrev = activeBom && productName.trim() === (activeBom.product_name || '').trim()
      if (productName.trim() && !(isNewDistinctFile && nameUnchangedFromPrev)) {
        fd.append('product_name', productName.trim())
      }
      if (hsCode.trim()) fd.append('hs_code', hsCode.trim())
      fd.append('exporting_country', exportingCountry)
      fd.append('importing_country', importingCountry)
      if (rvcMethod) fd.append('rvc_method', rvcMethod)
      if (exWorksPrice && Number(exWorksPrice) > 0) {
        fd.append('ex_works_price', exWorksPrice)
        fd.append('fob_value', exWorksPrice)
        fd.append('final_product_value', exWorksPrice)
      }
      fd.append('currency', currency)
      fd.append('update_existing', 'true')
      if (replaceActiveOnUpload && selectedBomId) {
        fd.append('replace_bom_id', selectedBomId)
      }

      const prevSelectedId = selectedBomId
      setUploadProgress(70)
      const uploaded = await api.uploadBom(fd)
      setUploadProgress(100)
      await reloadUserBoms()
      loadBomIntoWorkspace(uploaded)
      const wasUpdated = Boolean(prevSelectedId && uploaded.bom_id === prevSelectedId)
      setMessage(
        `${wasUpdated ? 'Updated' : 'Uploaded'} '${uploaded.original_filename || file.name}' (${uploaded.components.length} components parsed, ${(uploaded.extra_columns_json || []).length} custom columns preserved).`
      )
    } catch (err) {
      setWorkflowState('VALIDATION_FAILED')
      setErrorMsg(err instanceof Error ? err.message : 'BOM upload or parsing failed')
    } finally {
      setBusy(false)
      setTimeout(() => setUploadProgress(0), 600)
    }
  }

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (f) void processUploadFile(f)
    e.target.value = ''
  }

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setDragActive(false)
    const f = e.dataTransfer.files?.[0]
    if (f) void processUploadFile(f)
  }

  const handleConfirmMapping = async () => {
    if (!selectedBomId) return
    setBusy(true)
    setErrorMsg(null)
    setMessage(null)
    try {
      const res = await api.confirmBomMapping(selectedBomId, {
        column_mapping: mappingDraft,
        exporting_country: exportingCountry,
        importing_country: importingCountry,
        hs_code: hsCode.trim() || undefined,
        rvc_method_override: rvcMethod || undefined,
      })
      await reloadUserBoms()
      loadBomIntoWorkspace(res.bom, res.validation_report)
      setMessage('Column mapping confirmed and original rows re-parsed.')
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Column mapping update failed')
    } finally {
      setBusy(false)
    }
  }

  const handleRevalidateBom = async () => {
    if (!selectedBomId) return
    setBusy(true)
    setErrorMsg(null)
    setMessage(null)
    try {
      const numVal = exWorksPrice.trim() ? Number(exWorksPrice) : undefined
      const res = await api.revalidateBom(selectedBomId, {
        product_name: productName.trim() || 'Uploaded Product',
        hs_code: hsCode.trim() || undefined,
        ex_works_price: numVal && numVal > 0 ? numVal : undefined,
        fob_value: numVal && numVal > 0 ? numVal : undefined,
        final_product_value: numVal && numVal > 0 ? numVal : undefined,
        currency,
        components,
        exporting_country: exportingCountry,
        importing_country: importingCountry,
        rvc_method_override: rvcMethod || undefined,
      })
      await reloadUserBoms()
      loadBomIntoWorkspace(res.bom, res.validation_report)
      setMessage(
        res.validation_report.workflow_state === 'READY_FOR_COMPLIANCE'
          ? 'All required fields validated (GREEN). BOM is READY_FOR_COMPLIANCE.'
          : `Revalidated BOM (${res.validation_report.workflow_state}): ${res.validation_report.summary.missing_required_fields} missing required, ${res.validation_report.summary.invalid_fields} invalid.`
      )
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Revalidation failed')
    } finally {
      setBusy(false)
    }
  }

  const handleEnrichCatalogAndEvidence = async () => {
    if (!selectedBomId) return
    setBusy(true)
    setErrorMsg(null)
    try {
      const res = await api.enrichBom(selectedBomId)
      const valRes = await api.validateBom(res.bom.bom_id, {
        exporting_country: exportingCountry,
        importing_country: importingCountry,
        hs_code: hsCode.trim() || res.bom.hs_code,
        rvc_method_override: rvcMethod || undefined,
      })
      await reloadUserBoms()
      loadBomIntoWorkspace(valRes.bom, valRes.validation_report)
      const st = res.stats
      setMessage(
        `Catalog & Evidence lookup: ${st.prices_enriched_from_catalog} indicative price(s), ${st.origins_linked_from_certificates} origin certificate(s), ${st.hs_suggestions_added} unverified HS suggestion(s). Missing items retained as NULL/UNKNOWN.`
      )
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Enrichment failed')
    } finally {
      setBusy(false)
    }
  }

  const handleProceedToCompliance = async () => {
    if (!selectedBomId || (workflowState !== 'READY_FOR_COMPLIANCE' && workflowState !== 'EVALUATED')) {
      setErrorMsg('Cannot proceed to compliance until all required fields are GREEN and BOM is READY_FOR_COMPLIANCE.')
      return
    }
    const effectiveHs = hsCode.trim() || (activeBom?.hs_code && activeBom.hs_code !== '000000' ? activeBom.hs_code : '')
    if (!effectiveHs) {
      setErrorMsg('Please enter a valid Finished Product HS Code (e.g. 850760) in Section 1 before running FTA Compliance.')
      return
    }
    setBusy(true)
    setErrorMsg(null)
    try {
      const analysis = await api.analyzeCompliance({
        bom_id: selectedBomId,
        importing_country: importingCountry,
        exporting_country: exportingCountry,
        hs_code: effectiveHs,
        product_name: productName.trim() || activeBom?.product_name,
        rvc_method_override: rvcMethod || undefined,
        assessment_date: new Date().toISOString().slice(0, 10),
      })
      await reloadUserBoms()
      navigate(`/compliance?analysisId=${analysis.analysis_id}`)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Compliance execution failed')
    } finally {
      setBusy(false)
    }
  }

  const handleDeleteBom = async (id: string) => {
    await api.deleteBom(id)
    await reloadUserBoms()
    if (id === selectedBomId) {
      setSelectedBomId('')
      setActiveBom(null)
      setProductName('')
      setHsCode('')
      setExWorksPrice('')
      setComponents([])
      setValidationReport(null)
      setWorkflowState('PENDING_UPLOAD')
    }
  }

  const updateRow = (idx: number, field: keyof BOMComponent, val: any) => {
    setComponents((prev) => prev.map((row, i) => (i === idx ? { ...row, [field]: val } : row)))
  }

  const updateUnitOrQty = (idx: number, field: 'unit_price' | 'quantity', val: number | null) => {
    setComponents((prev) =>
      prev.map((row, i) => {
        if (i !== idx) return row
        const nextUnit = field === 'unit_price' ? val : row.unit_price ?? null
        const nextQty = field === 'quantity' ? (val ?? 0) : Number(row.quantity ?? 1)
        const computed =
          nextUnit !== null && nextUnit !== undefined && nextQty > 0
            ? Math.round(nextUnit * nextQty * 10000) / 10000
            : row.component_cost
        return {
          ...row,
          unit_price: nextUnit,
          quantity: nextQty,
          component_cost: computed ?? null,
          cost_basis: nextUnit !== null && nextUnit !== undefined ? 'UNIT_X_QTY' : row.cost_basis || 'UNKNOWN',
          price_verification_status:
            nextUnit !== null && nextUnit !== undefined ? 'USER_ENTERED' : 'UNVERIFIED',
        }
      })
    )
  }

  const updateLineTotal = (idx: number, val: number | null) => {
    setComponents((prev) =>
      prev.map((row, i) =>
        i === idx
          ? {
              ...row,
              component_cost: val,
              cost_basis: val !== null && val !== undefined ? 'LINE_ITEM_TOTAL' : 'UNKNOWN',
              price_verification_status: val !== null && val !== undefined ? 'USER_ENTERED' : 'UNVERIFIED',
            }
          : row
      )
    )
  }

  const confirmHs = (idx: number) => {
    setComponents((prev) =>
      prev.map((row, i) =>
        i === idx
          ? {
              ...row,
              hs_human_confirmed: true,
              hs_verification_status: 'HUMAN_CONFIRMED',
              hs_classification_source: 'MANUAL_CONFIRMATION',
            }
          : row
      )
    )
  }

  const addManualRow = () => {
    setComponents((prev) => [
      ...prev,
      {
        component_name: '',
        currency,
        quantity: 1,
        unit: 'unit',
        origin_status: 'UNKNOWN',
      },
    ])
  }

  const handleUploadCert = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    const fd = new FormData()
    fd.append('file', f)
    fd.append('document_name', certDocName)
    fd.append('certificate_type', certType)
    fd.append('issuing_organization', certIssuer)
    fd.append('country', certCountry)
    fd.append('issue_date', new Date().toISOString().slice(0, 10))
    if (selectedBomId) fd.append('bom_id', selectedBomId)
    await api.uploadEvidence(fd)
    await reloadCerts()
    setMessage(`Attached supporting origin document '${certDocName}'.`)
  }

  const cellBorder = (cell?: BOMValidationCell) => {
    if (!cell) return 'border-slate-700/80 text-slate-200'
    if (cell.color === 'GREEN') return 'border-emerald-500/60 bg-emerald-500/5 text-emerald-100'
    if (cell.color === 'RED') return 'border-rose-500/70 bg-rose-500/10 text-rose-100'
    return 'border-amber-500/60 bg-amber-500/5 text-amber-100'
  }

  const reportMap = new Map<string, BOMValidationReport['components'][number]>()
  ;(validationReport?.components || []).forEach((cr) => {
    if (cr.component_id) reportMap.set(cr.component_id, cr)
  })

  const rowsWithValidation = components.map((c, idx) => {
    const vRow = (c.component_id && reportMap.get(c.component_id)) || validationReport?.components?.[idx]
    return { c, idx, vRow }
  })

  const filteredRows = rowsWithValidation.filter(({ vRow }) => {
    if (filterMode === 'ALL' || !vRow) return true
    if (filterMode === 'MISSING_REQUIRED') return vRow.row_status === 'RED'
    if (filterMode === 'OPTIONAL_MISSING') return vRow.row_status === 'YELLOW'
    if (filterMode === 'VALID') return vRow.row_status === 'GREEN'
    return true
  })

  const isReadyForCompliance = workflowState === 'READY_FOR_COMPLIANCE' || workflowState === 'EVALUATED'

  return (
    <div className="space-y-6">
      {/* Header + Workflow State Gate */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100 tracking-tight">
            User-Driven BOM Upload &amp; Dynamic Validation
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Upload your product BOM (.csv / .xlsx), verify detected column mappings, complete missing rule-specific inputs, and revalidate before FTA compliance.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 flex items-center gap-2 text-xs">
            <span className="text-slate-400 uppercase tracking-wider text-[10px]">Workflow State</span>
            <StatusBadge value={workflowState} />
          </div>
          {userBoms && userBoms.length > 0 && (
            <button
              onClick={() => setManageMode((v) => !v)}
              className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200"
            >
              Uploaded BOMs ({userBoms.length})
            </button>
          )}
        </div>
      </div>

      {/* Previously Uploaded User BOMs Drawer */}
      {manageMode && userBoms && (
        <div className="rounded-xl bg-[#0f172a] border border-cyan-500/30 p-4 space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
            Your Uploaded &amp; Saved BOMs ({userBoms.length})
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 max-h-60 overflow-y-auto">
            {userBoms.map((b) => (
              <div
                key={b.bom_id}
                className={`rounded-lg border p-3 text-xs flex flex-col justify-between gap-2 ${
                  b.bom_id === selectedBomId ? 'bg-slate-800/80 border-cyan-500/50' : 'bg-slate-900 border-slate-800'
                }`}
              >
                <div>
                  <div className="font-medium text-slate-100">{b.product_name}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    HS {b.hs_code} · {b.components.length} rows · {b.original_filename || 'Manual'}
                  </div>
                  <div className="mt-1.5">
                    <StatusBadge value={b.workflow_state || 'NEEDS_USER_INPUT'} />
                  </div>
                </div>
                <div className="flex items-center justify-between pt-2 border-t border-slate-800">
                  <button
                    onClick={() => {
                      loadBomIntoWorkspace(b)
                      setManageMode(false)
                    }}
                    className="text-cyan-400 hover:text-cyan-300 font-medium"
                  >
                    Open &amp; Validate
                  </button>
                  <button
                    onClick={() => void handleDeleteBom(b.bom_id)}
                    className="text-rose-400 hover:text-rose-300 inline-flex items-center gap-1"
                  >
                    <Trash2 className="w-3 h-3" /> Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Trade Context & Drag-and-Drop Upload Section */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            1. Product &amp; Trade Route Context (Drives Mandatory Field Requirements)
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Exporting Country</label>
              <select
                value={exportingCountry}
                onChange={(e) => setExportingCountry(e.target.value)}
                className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
              >
                <option value="IN">India (IN)</option>
                <option value="CN">China (CN)</option>
                <option value="GB">United Kingdom (GB)</option>
                <option value="US">United States (US)</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Importing Country</label>
              <select
                value={importingCountry}
                onChange={(e) => setImportingCountry(e.target.value)}
                className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
              >
                <option value="GB">United Kingdom (GB)</option>
                <option value="IN">India (IN)</option>
                <option value="US">United States (US)</option>
                <option value="CN">China (CN)</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">RVC Formula</label>
              <select
                value={rvcMethod}
                onChange={(e) => setRvcMethod(e.target.value)}
                className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
              >
                <option value="">Agreement Rule Default</option>
                <option value="EX_WORKS">Ex-Works (Build-Down)</option>
                <option value="BUILD_DOWN">FOB Build-Down</option>
                <option value="BUILD_UP">Build-Up</option>
                <option value="NET_COST">Net Cost</option>
                <option value="MAX_NOM">MaxNOM</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <div className="sm:col-span-2">
              <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Product Name</label>
              <input
                value={productName}
                onChange={(e) => setProductName(e.target.value)}
                placeholder="Defaults to uploaded filename if blank"
                className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Finished Product HS</label>
              <input
                value={hsCode}
                onChange={(e) => setHsCode(e.target.value)}
                placeholder="e.g. 850760, 847130"
                className={`w-full rounded-lg bg-slate-900 border px-3 py-2 text-xs font-mono ${
                  validationReport?.header_hs_code?.color === 'RED'
                    ? 'border-rose-500/70 bg-rose-500/10 text-rose-200'
                    : validationReport?.header_hs_code?.color === 'GREEN'
                    ? 'border-emerald-500/60 text-emerald-200'
                    : 'border-slate-700 text-cyan-300'
                }`}
              />
            </div>
            <div>
              <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">
                {reqProfile?.valuation_field === 'fob_value' ? 'FOB Valuation' : 'Ex-Works Valuation'}
              </label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  value={exWorksPrice}
                  onChange={(e) => setExWorksPrice(e.target.value)}
                  placeholder="Required for RVC"
                  className={`w-full rounded-lg bg-slate-900 border px-2.5 py-2 text-xs font-mono ${
                    validationReport?.header_valuation?.color === 'RED'
                      ? 'border-rose-500/70 text-rose-200'
                      : validationReport?.header_valuation?.color === 'GREEN'
                      ? 'border-emerald-500/60 text-emerald-200'
                      : 'border-slate-700 text-slate-100'
                  }`}
                />
                <select
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                  className="rounded-lg bg-slate-900 border border-slate-700 px-2 py-2 text-xs text-slate-200"
                >
                  <option value="USD">USD</option>
                  <option value="INR">INR</option>
                  <option value="GBP">GBP</option>
                  <option value="EUR">EUR</option>
                  <option value="CNY">CNY</option>
                </select>
              </div>
            </div>
          </div>

          {reqProfile && (
            <div className="rounded-lg bg-slate-900/90 border border-slate-800 px-3.5 py-2.5 text-[11px] flex flex-wrap items-center justify-between gap-2">
              <div className="text-slate-300">
                <strong className="text-cyan-300">{reqProfile.agreement_name || 'No Applicable FTA'}</strong> ·{' '}
                <span>{reqProfile.rule_summary}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <span className="px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/30 text-rose-200">
                  Required: {Object.entries(reqProfile.fields).filter(([, v]) => v.requirement === 'REQUIRED').map(([k]) => k).join(', ')}
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Drag and Drop Upload Zone */}
        <div
          onDragOver={(e) => {
            e.preventDefault()
            setDragActive(true)
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          className={`lg:col-span-5 rounded-xl border-2 border-dashed p-5 flex flex-col items-center justify-center text-center gap-3 transition-colors ${
            dragActive
              ? 'bg-cyan-500/10 border-cyan-400'
              : 'bg-[#0f172a] border-slate-700 hover:border-cyan-500/50'
          }`}
        >
          <Upload className="w-8 h-8 text-cyan-400" />
          <div>
            <div className="text-sm font-medium text-slate-100">
              Drag &amp; drop your BOM file (.csv, .xlsx, .xls)
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Headers are intelligently mapped; custom columns &amp; original raw values are preserved intact.
            </p>
          </div>
          <label className="cursor-pointer inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-slate-950 font-semibold text-xs transition-colors">
            <Upload className="w-3.5 h-3.5" />
            <span>{busy ? 'Analyzing Upload...' : activeBom ? 'Upload New / Updated BOM' : 'Upload BOM File'}</span>
            <input type="file" accept=".csv,.xlsx,.xls" onChange={handleFileInput} className="hidden" />
          </label>
          {activeBom && (
            <label className="inline-flex items-center gap-2 text-[11px] text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={replaceActiveOnUpload}
                onChange={(e) => setReplaceActiveOnUpload(e.target.checked)}
                className="accent-cyan-400"
              />
              <span>Update currently open uploaded BOM ({activeBom.original_filename || activeBom.product_name})</span>
            </label>
          )}
          {uploadProgress > 0 && (
            <div className="w-full max-w-xs space-y-1">
              <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                <div style={{ width: `${uploadProgress}%` }} className="h-full bg-cyan-400 transition-all" />
              </div>
              <div className="text-[11px] text-cyan-300">Analyzing columns &amp; validating rules... {uploadProgress}%</div>
            </div>
          )}
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-lg bg-rose-500/15 border border-rose-500/40 px-4 py-3 text-xs text-rose-200 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0 text-rose-400" />
          <span>{errorMsg}</span>
        </div>
      )}

      {message && (
        <div className="rounded-lg bg-slate-900 border border-cyan-500/30 px-4 py-2.5 text-xs text-cyan-200">{message}</div>
      )}

      {/* Recommended BOM Column Format Guide */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
            <FileSpreadsheet className="w-4 h-4 text-cyan-400" />
            <span>Recommended BOM File Column Format (.csv / .xlsx)</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleDownloadTemplateCsv}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-medium"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Download CSV Template</span>
            </button>
            <button
              onClick={() => setShowFormatGuide((v) => !v)}
              className="text-xs text-slate-400 hover:text-slate-200 px-2 py-1"
            >
              {showFormatGuide ? 'Hide Format Guide' : 'Show Format Guide'}
            </button>
          </div>
        </div>

        {showFormatGuide && (
          <div className="space-y-2.5">
            <p className="text-[11px] text-slate-400">
              Also set <strong className="text-slate-200">Finished Product HS</strong> (6–10 digits, e.g. <span className="font-mono text-cyan-300">850760</span>) and <strong className="text-slate-200">Ex-Works / FOB Price</strong> in Section 1 above for RVC &amp; tariff-shift evaluation. Custom columns in your sheet are preserved automatically.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[11px] border-collapse">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400 uppercase text-[10px]">
                    <th className="py-1.5 pr-3">Column Header</th>
                    <th className="py-1.5 pr-3">Accepted Aliases</th>
                    <th className="py-1.5 pr-3">Rule Level</th>
                    <th className="py-1.5 pr-3">Expected Format</th>
                    <th className="py-1.5">Example Value</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70 text-slate-300">
                  <tr>
                    <td className="py-1.5 pr-3 font-mono text-cyan-300">Component Name</td>
                    <td className="py-1.5 pr-3 text-slate-400">component, part_name, item_name</td>
                    <td className="py-1.5 pr-3"><span className="text-rose-300 font-semibold">Required</span></td>
                    <td className="py-1.5 pr-3">Non-empty text</td>
                    <td className="py-1.5 font-mono text-slate-200">Lithium-ion cell 21700</td>
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-3 font-mono text-cyan-300">HS Code</td>
                    <td className="py-1.5 pr-3 text-slate-400">component_hs_code, tariff_code, hts</td>
                    <td className="py-1.5 pr-3"><span className="text-rose-300 font-semibold">Required (Tariff Shift)</span></td>
                    <td className="py-1.5 pr-3">4–10 digits (Ch. 01–99, no 00)</td>
                    <td className="py-1.5 font-mono text-slate-200">850760</td>
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-3 font-mono text-cyan-300">Quantity</td>
                    <td className="py-1.5 pr-3 text-slate-400">qty, count, component_quantity</td>
                    <td className="py-1.5 pr-3"><span className="text-rose-300 font-semibold">Required</span></td>
                    <td className="py-1.5 pr-3">Positive number (&gt; 0)</td>
                    <td className="py-1.5 font-mono text-slate-200">100</td>
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-3 font-mono text-cyan-300">Unit Price / Total Line Cost</td>
                    <td className="py-1.5 pr-3 text-slate-400">unit_cost, component_cost, line_total</td>
                    <td className="py-1.5 pr-3"><span className="text-rose-300 font-semibold">Required (RVC)</span></td>
                    <td className="py-1.5 pr-3">Numeric &ge; 0 (supply unit OR line total)</td>
                    <td className="py-1.5 font-mono text-slate-200">4.20 or 420.00</td>
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-3 font-mono text-cyan-300">Currency</td>
                    <td className="py-1.5 pr-3 text-slate-400">curr, ccy</td>
                    <td className="py-1.5 pr-3"><span className="text-rose-300 font-semibold">Required (RVC)</span></td>
                    <td className="py-1.5 pr-3">3-letter ISO-4217 code</td>
                    <td className="py-1.5 font-mono text-slate-200">USD / INR / GBP / CNY</td>
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-3 font-mono text-cyan-300">Declared Country of Origin</td>
                    <td className="py-1.5 pr-3 text-slate-400">country_of_origin, coo, origin_country_code</td>
                    <td className="py-1.5 pr-3"><span className="text-rose-300 font-semibold">Required (FTA)</span></td>
                    <td className="py-1.5 pr-3">Country name or ISO-2 (e.g. IN, CN, JP, KR)</td>
                    <td className="py-1.5 font-mono text-slate-200">India / IN</td>
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-3 font-mono text-cyan-300">Origin Status</td>
                    <td className="py-1.5 pr-3 text-slate-400">originating_status</td>
                    <td className="py-1.5 pr-3"><span className="text-rose-300 font-semibold">Required (FTA)</span></td>
                    <td className="py-1.5 pr-3">DECLARED | ORIGINATING | NON_ORIGINATING | UNKNOWN</td>
                    <td className="py-1.5 font-mono text-slate-200">DECLARED</td>
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-3 font-mono text-slate-200">MPN, Unit, Supplier Name, Supplier Country, Manufacturer, Manufacturing Process, Evidence Reference</td>
                    <td className="py-1.5 pr-3 text-slate-400">part_number, uom, vendor, process, certificate</td>
                    <td className="py-1.5 pr-3"><span className="text-amber-300 font-medium">Optional / Process Rule</span></td>
                    <td className="py-1.5 pr-3">Text / ISO-2 supplier country (stored separately from CoO)</td>
                    <td className="py-1.5 font-mono text-slate-400">INR21700-50E, pcs, SMT assembly</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* Active Uploaded BOM Sections */}
      {activeBom ? (
        <>
          {/* Column Mapping Preview */}
          {activeBom.column_mapping_json && Object.keys(activeBom.column_mapping_json).length > 0 && (
            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
                  <Columns className="w-4 h-4 text-cyan-400" />
                  <span>
                    Detected Column Mapping Preview ({activeBom.original_filename || 'Uploaded File'})
                  </span>
                  {(validationReport?.uncertain_mappings?.length || 0) > 0 && (
                    <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-200 text-[10px]">
                      {validationReport?.uncertain_mappings.length} mapping(s) require confirmation
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setShowMappingEditor((v) => !v)}
                    className="text-xs text-slate-400 hover:text-slate-200"
                  >
                    {showMappingEditor ? 'Hide Mapping' : 'Show Mapping'}
                  </button>
                  <button
                    onClick={() => void handleConfirmMapping()}
                    disabled={busy}
                    className="px-3 py-1 rounded bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-xs font-medium"
                  >
                    Confirm Column Mapping &amp; Re-Parse
                  </button>
                </div>
              </div>

              {showMappingEditor && (
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2 text-xs">
                  {Object.entries(activeBom.column_mapping_json).map(([srcHeader, meta]) => {
                    const m = meta as ColumnMappingEntry
                    return (
                      <div
                        key={srcHeader}
                        className={`rounded-lg border p-2.5 space-y-1 ${
                          m.needs_confirmation && !m.confirmed
                            ? 'bg-amber-500/10 border-amber-500/40'
                            : 'bg-slate-900/80 border-slate-800'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-mono text-slate-200 truncate" title={srcHeader}>
                            {srcHeader}
                          </span>
                          <span className="text-[10px] text-slate-400">{Math.round((m.confidence || 1) * 100)}%</span>
                        </div>
                        <select
                          value={mappingDraft[srcHeader] || m.target_field}
                          onChange={(e) => setMappingDraft((prev) => ({ ...prev, [srcHeader]: e.target.value }))}
                          className="w-full rounded bg-slate-950 border border-slate-700 px-2 py-1 text-[11px] text-cyan-200"
                        >
                          {CANONICAL_TARGET_OPTIONS.map(([val, lbl]) => (
                            <option key={val} value={val}>
                              {lbl}
                            </option>
                          ))}
                        </select>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )}

          {/* BOM Validation Summary Cards */}
          {validationReport && (
            <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    BOM Validation Summary — Completion {validationReport.summary.completion_pct}%
                  </div>
                  <div className="text-[11px] text-slate-400">
                    GREEN = Validated required/optional · RED = Missing required or invalid format · YELLOW = Optional / unconfirmed
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    onClick={() => void handleEnrichCatalogAndEvidence()}
                    disabled={busy}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-cyan-200"
                  >
                    <Search className="w-3.5 h-3.5" /> Match Catalog &amp; Evidence
                  </button>
                  <button
                    onClick={() => void handleRevalidateBom()}
                    disabled={busy}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-slate-950 font-semibold text-xs"
                  >
                    <RefreshCw className="w-3.5 h-3.5" /> Revalidate BOM
                  </button>
                  <button
                    onClick={() => void handleProceedToCompliance()}
                    disabled={busy || !isReadyForCompliance}
                    title={
                      isReadyForCompliance
                        ? 'Run deterministic FTA & Rules-of-Origin evaluation'
                        : 'Resolve all RED required/invalid fields and click Revalidate BOM first'
                    }
                    className={`inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg font-semibold text-xs transition-colors ${
                      isReadyForCompliance
                        ? 'bg-emerald-500 hover:bg-emerald-400 text-slate-950'
                        : 'bg-slate-800 text-slate-500 border border-slate-700 cursor-not-allowed'
                    }`}
                  >
                    <Play className="w-3.5 h-3.5" /> Proceed to FTA Compliance &rarr;
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-3">
                  <div className="text-slate-400 text-[11px]">Total Components</div>
                  <div className="text-lg font-mono font-semibold text-slate-100 mt-0.5">
                    {validationReport.summary.total_components}
                  </div>
                </div>
                <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/30 p-3">
                  <div className="text-emerald-300 text-[11px]">Valid Required (GREEN)</div>
                  <div className="text-lg font-mono font-semibold text-emerald-200 mt-0.5">
                    {validationReport.summary.valid_required_fields}
                  </div>
                </div>
                <div className="rounded-lg bg-rose-500/10 border border-rose-500/30 p-3">
                  <div className="text-rose-300 text-[11px]">Missing Required (RED)</div>
                  <div className="text-lg font-mono font-semibold text-rose-200 mt-0.5">
                    {validationReport.summary.missing_required_fields}
                  </div>
                </div>
                <div className="rounded-lg bg-rose-500/15 border border-rose-500/40 p-3">
                  <div className="text-rose-200 text-[11px]">Invalid Format (RED)</div>
                  <div className="text-lg font-mono font-semibold text-rose-100 mt-0.5">
                    {validationReport.summary.invalid_fields}
                  </div>
                </div>
                <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 p-3">
                  <div className="text-amber-300 text-[11px]">Optional Missing (YELLOW)</div>
                  <div className="text-lg font-mono font-semibold text-amber-200 mt-0.5">
                    {validationReport.summary.optional_missing_fields}
                  </div>
                </div>
              </div>

              {(validationReport.header_hs_code?.color === 'RED' ||
                validationReport.header_valuation?.color === 'RED') && (
                <div className="rounded-lg bg-rose-500/10 border border-rose-500/40 px-3.5 py-2.5 text-xs text-rose-200 space-y-1">
                  {validationReport.header_hs_code?.color === 'RED' && (
                    <div>
                      <strong>Finished Product HS Required:</strong> {validationReport.header_hs_code.explanation}
                    </div>
                  )}
                  {validationReport.header_valuation?.color === 'RED' && (
                    <div>
                      <strong>Header Valuation Required:</strong> {validationReport.header_valuation.explanation}
                    </div>
                  )}
                </div>
              )}

              {validationReport.duplicate_warnings.length > 0 && (
                <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 px-3.5 py-2 text-xs text-amber-200 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0 text-amber-400" />
                  <span>
                    Duplicate component rows detected ({validationReport.duplicate_warnings.map((d) => `rows ${d.rows.join('&')}`).join('; ')}). Verify quantities to prevent double-counting.
                  </span>
                </div>
              )}
            </div>
          )}

          {/* Color-Coded Editable Validation Table */}
          <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  Color-Coded Validation Table ({filteredRows.length} / {components.length})
                </span>
                <div className="flex flex-wrap gap-1.5 ml-2">
                  {(
                    [
                      ['ALL', 'All Fields'],
                      ['MISSING_REQUIRED', 'Missing Required (RED)'],
                      ['OPTIONAL_MISSING', 'Optional Missing (YELLOW)'],
                      ['VALID', 'Valid (GREEN)'],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setFilterMode(key)}
                      className={`px-2.5 py-1 rounded-md text-[11px] font-medium border ${
                        filterMode === key
                          ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-200'
                          : 'bg-slate-900 border-slate-700/80 text-slate-400 hover:text-slate-200'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
              <button
                onClick={addManualRow}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
              >
                <Plus className="w-3.5 h-3.5" /> Add Component
              </button>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-900/90 text-slate-400 uppercase tracking-wider border-b border-slate-800">
                  <tr>
                    <th className="px-3 py-3">Component / Original / Extra</th>
                    <th className="px-3 py-3">Qty</th>
                    <th className="px-3 py-3">Unit Price</th>
                    <th className="px-3 py-3">Total Cost &amp; Curr</th>
                    <th className="px-3 py-3">Declared CoO &amp; Status</th>
                    <th className="px-3 py-3">HS Code</th>
                    <th className="px-3 py-3">Process / Supplier</th>
                    <th className="px-3 py-3"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {filteredRows.map(({ c, idx, vRow }) => {
                    const cells = vRow?.cells || {}
                    const cQty = cells.quantity
                    const cUnit = cells.unit_price
                    const cTotal = cells.component_cost
                    const cCur = cells.currency
                    const cCoo = cells.country_of_origin
                    const cOs = cells.origin_status
                    const cHs = cells.hs_code
                    const cProc = cells.manufacturing_process
                    const cSup = cells.supplier_name
                    const extras = Object.entries(c.extra_attributes_json || vRow?.extra_attributes || {})
                    return (
                      <tr key={c.component_id || idx} className="hover:bg-slate-900/40 align-top">
                        <td className="px-3 py-2.5 space-y-1 min-w-[210px]">
                          <input
                            value={c.component_name}
                            onChange={(e) => updateRow(idx, 'component_name', e.target.value)}
                            className={`w-full border rounded px-2 py-1 ${cellBorder(cells.component_name)}`}
                          />
                          <div className="flex flex-wrap items-center gap-1 text-[10px]">
                            {vRow && <StatusBadge value={vRow.row_status} />}
                            {c.mpn && <span className="font-mono text-slate-400">MPN: {c.mpn}</span>}
                            {Object.keys(c.enrichment_provenance_json || {}).length > 0 && (
                              <span className="px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-300 border border-blue-500/30">
                                User Enriched
                              </span>
                            )}
                          </div>
                          {extras.length > 0 && (
                            <div className="text-[10px] text-slate-400 space-y-0.5 pt-1">
                              {extras.slice(0, 3).map(([ek, ev]) => (
                                <div key={ek}>
                                  <span className="text-slate-500">{ek}:</span> {String(ev || '—')}
                                </div>
                              ))}
                            </div>
                          )}
                        </td>

                        <td className="px-3 py-2.5 space-y-1 min-w-[90px]">
                          <input
                            type="number"
                            value={c.quantity ?? ''}
                            onChange={(e) =>
                              updateUnitOrQty(idx, 'quantity', e.target.value === '' ? null : Number(e.target.value))
                            }
                            className={`w-20 border rounded px-2 py-1 font-mono ${cellBorder(cQty)}`}
                          />
                          <div className="text-[10px] text-slate-400">
                            {cQty?.original_value !== undefined && cQty?.original_value !== null && (
                              <div>Orig: {cQty.original_value || 'blank'}</div>
                            )}
                            <div>{cQty?.requirement}</div>
                          </div>
                        </td>

                        <td className="px-3 py-2.5 space-y-1 min-w-[125px]">
                          <input
                            type="number"
                            value={c.unit_price ?? ''}
                            placeholder="NULL"
                            onChange={(e) =>
                              updateUnitOrQty(idx, 'unit_price', e.target.value === '' ? null : Number(e.target.value))
                            }
                            className={`w-24 border rounded px-2 py-1 font-mono ${cellBorder(cUnit)}`}
                          />
                          <div className="text-[10px] text-slate-400">
                            {cUnit?.explanation}
                          </div>
                        </td>

                        <td className="px-3 py-2.5 space-y-1 min-w-[155px]">
                          <div className="flex gap-1">
                            <input
                              type="number"
                              value={c.component_cost ?? ''}
                              placeholder="NULL"
                              onChange={(e) =>
                                updateLineTotal(idx, e.target.value === '' ? null : Number(e.target.value))
                              }
                              className={`w-24 border rounded px-2 py-1 font-mono ${cellBorder(cTotal)}`}
                            />
                            <input
                              value={c.currency || ''}
                              onChange={(e) => updateRow(idx, 'currency', e.target.value.toUpperCase())}
                              className={`w-14 border rounded px-1.5 py-1 font-mono text-[11px] ${cellBorder(cCur)}`}
                            />
                          </div>
                          <div className="text-[10px] text-slate-400">
                            {cTotal?.requirement} · {c.cost_basis || 'UNKNOWN'} · {c.price_verification_status || 'UNVERIFIED'}
                          </div>
                        </td>

                        <td className="px-3 py-2.5 space-y-1 min-w-[225px]">
                          <div className="flex gap-1">
                            <input
                              value={c.country_of_origin || ''}
                              placeholder="Missing CoO"
                              onChange={(e) => updateRow(idx, 'country_of_origin', e.target.value)}
                              className={`w-24 border rounded px-2 py-1 text-[11px] ${cellBorder(cCoo)}`}
                            />
                            <input
                              value={c.origin_country_code || ''}
                              placeholder="ISO"
                              onChange={(e) => updateRow(idx, 'origin_country_code', e.target.value.toUpperCase())}
                              className={`w-12 border rounded px-1.5 py-1 font-mono text-[11px] ${cellBorder(cCoo)}`}
                            />
                            <select
                              value={c.origin_status}
                              onChange={(e) => updateRow(idx, 'origin_status', e.target.value)}
                              className={`border rounded px-1.5 py-1 text-[11px] ${cellBorder(cOs)}`}
                            >
                              <option value="UNKNOWN">UNKNOWN</option>
                              <option value="DECLARED">DECLARED</option>
                              <option value="DECLARED_TEST">DECLARED_TEST</option>
                              <option value="ORIGINATING">ORIGINATING</option>
                              <option value="NON_ORIGINATING">NON_ORIGINATING</option>
                            </select>
                          </div>
                          <div className="text-[10px] text-slate-400">
                            {cCoo?.normalized_value ? `Normalized: ${cCoo.normalized_value} · ` : 'Missing · '}
                            {(cCoo?.color === 'RED' && cCoo.explanation) || (cOs?.color === 'RED' && cOs.explanation) || cOs?.explanation}
                          </div>
                        </td>

                        <td className="px-3 py-2.5 space-y-1 min-w-[140px]">
                          <div className="flex gap-1 items-center">
                            <input
                              value={c.hs_code || ''}
                              placeholder="HS code"
                              onChange={(e) => updateRow(idx, 'hs_code', e.target.value)}
                              className={`w-20 border rounded px-2 py-1 font-mono ${cellBorder(cHs)}`}
                            />
                            {c.hs_code && !c.hs_human_confirmed && (
                              <button
                                type="button"
                                onClick={() => confirmHs(idx)}
                                className="px-1.5 py-1 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-200 text-[10px]"
                              >
                                Confirm
                              </button>
                            )}
                          </div>
                          <div className="text-[10px] text-slate-400">{cHs?.explanation}</div>
                        </td>

                        <td className="px-3 py-2.5 space-y-1 min-w-[165px]">
                          <input
                            value={c.manufacturing_process || ''}
                            placeholder="Process (opt/req)"
                            onChange={(e) => updateRow(idx, 'manufacturing_process', e.target.value)}
                            className={`w-full border rounded px-2 py-1 text-[11px] ${cellBorder(cProc)}`}
                          />
                          <input
                            value={c.supplier_name || ''}
                            placeholder="Supplier (optional)"
                            onChange={(e) => updateRow(idx, 'supplier_name', e.target.value)}
                            className={`w-full border rounded px-2 py-0.5 text-[11px] ${cellBorder(cSup)}`}
                          />
                        </td>

                        <td className="px-3 py-2.5">
                          <button
                            onClick={() => setComponents((prev) => prev.filter((_, i) => i !== idx))}
                            className="p-1.5 text-slate-500 hover:text-rose-400"
                            title="Remove component"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Origin Evidence & Supporting Documents */}
          <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
                <FileBadge className="w-4 h-4 text-cyan-400" />
                <span>Supporting Origin Evidence ({certificates?.length || 0})</span>
              </div>
              <span className="text-[11px] text-slate-500">User documents stay tagged USER_UPLOADED separately from official rulings</span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-5 gap-3 items-end">
              <div>
                <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Document Name</label>
                <input
                  value={certDocName}
                  onChange={(e) => setCertDocName(e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Type</label>
                <select
                  value={certType}
                  onChange={(e) => setCertType(e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
                >
                  <option value="COO">Certificate of Origin</option>
                  <option value="SUPPLIER_DECLARATION">Supplier Declaration</option>
                  <option value="COMMERCIAL_INVOICE">Commercial Invoice</option>
                  <option value="PRODUCTION_RECORD">Production Record</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Issuer</label>
                <input
                  value={certIssuer}
                  onChange={(e) => setCertIssuer(e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
                />
              </div>
              <div>
                <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Country</label>
                <input
                  value={certCountry}
                  onChange={(e) => setCertCountry(e.target.value.toUpperCase())}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs font-mono text-slate-100"
                />
              </div>
              <label className="cursor-pointer inline-flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-cyan-300">
                <Upload className="w-3.5 h-3.5" />
                <span>Attach File</span>
                <input type="file" onChange={handleUploadCert} className="hidden" />
              </label>
            </div>
          </div>
        </>
      ) : (
        <div className="rounded-xl bg-[#0f172a] border border-slate-800 p-8 text-center space-y-2">
          <CheckCircle2 className="w-8 h-8 text-cyan-400 mx-auto" />
          <div className="text-sm font-medium text-slate-200">
            Waiting for User BOM Upload (PENDING_UPLOAD)
          </div>
          <p className="text-xs text-slate-400 max-w-xl mx-auto">
            Upload your own CSV or Excel BOM above to analyze, update, and validate components. Only user-uploaded BOMs are stored and evaluated.
          </p>
        </div>
      )}
    </div>
  )
}
