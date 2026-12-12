import React, { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Upload,
  Plus,
  Trash2,
  AlertTriangle,
  Play,
  CheckCircle2,
  Save,
  FilePlus2,
  Search,
  FileBadge,
} from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { StatusBadge } from '../components/common/StatusBadge'
import type { BOMComponent, CatalogComponent } from '../types'

export const BOMAnalyzer: React.FC = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const requestedBomId = searchParams.get('bomId')
  const { data: boms, reload } = useAsync(() => api.listBoms(), [])
  const [selectedBomId, setSelectedBomId] = useState<string>('')
  const [productName, setProductName] = useState('EV Lithium-Ion Battery Pack (48V/100Ah)')
  const [hsCode, setHsCode] = useState('850760')
  const [exWorksPrice, setExWorksPrice] = useState<number>(85000)
  const [currency, setCurrency] = useState('INR')
  const [sourceDataset, setSourceDataset] = useState<string>('')
  const [verificationStatus, setVerificationStatus] = useState<string>('ILLUSTRATIVE_DEMO')
  const [components, setComponents] = useState<BOMComponent[]>([])

  const [importingCountry, setImportingCountry] = useState('GB')
  const [exportingCountry, setExportingCountry] = useState('IN')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [manageMode, setManageMode] = useState(false)

  // HuggingFace 791-Component Catalog modal/drawer state
  const [showCatalog, setShowCatalog] = useState(false)
  const [catalogQuery, setCatalogQuery] = useState('')
  const [catalogItems, setCatalogItems] = useState<CatalogComponent[]>([])

  // Origin Evidence / Certificate upload state
  const { data: certificates, reload: reloadCerts } = useAsync(
    () => api.listEvidence(selectedBomId || undefined),
    [selectedBomId]
  )
  const [certDocName, setCertDocName] = useState('Supplier Origin Declaration')
  const [certType, setCertType] = useState('SUPPLIER_DECLARATION')
  const [certIssuer, setCertIssuer] = useState('Manufacturer Quality Dept')
  const [certCountry, setCertCountry] = useState('IN')

  useEffect(() => {
    if (!boms || boms.length === 0) return
    if (requestedBomId) {
      const target = boms.find((b) => b.bom_id === requestedBomId)
      if (target && target.bom_id !== selectedBomId) {
        loadBomIntoForm(target)
        return
      }
    }
    if (!selectedBomId) {
      const first = boms.find((b) => b.hs_code === '850760') || boms[0]
      loadBomIntoForm(first)
    }
  }, [boms, selectedBomId, requestedBomId])

  const loadBomIntoForm = (found: any) => {
    setSelectedBomId(found.bom_id)
    setProductName(found.product_name)
    setHsCode(found.hs_code)
    setExWorksPrice(found.ex_works_price || found.final_product_value || 0)
    setCurrency(found.currency || 'INR')
    setSourceDataset(found.source_dataset || '')
    setVerificationStatus(found.verification_status || 'USER_ENTERED')
    setComponents(found.components || [])
  }

  const selectExistingBom = (id: string) => {
    const found = boms?.find((b) => b.bom_id === id)
    if (found) loadBomIntoForm(found)
  }

  const handleCreateNewBom = async () => {
    setBusy(true)
    setMessage(null)
    try {
      const created = await api.createBom({
        product_name: 'New Custom Product BOM',
        hs_code: '850760',
        ex_works_price: 50000,
        final_product_value: 50000,
        fob_value: 50000,
        currency: 'INR',
        is_sample: false,
        components: [
          {
            component_name: 'Primary Assembly Component',
            hs_code: '850790',
            supplier_country: 'IN',
            country_of_origin: 'IN',
            component_cost: 25000,
            currency: 'INR',
            quantity: 1,
            unit: 'unit',
            origin_status: 'ORIGINATING',
          },
        ],
      })
      await reload()
      loadBomIntoForm(created)
      setMessage(`Created new BOM '${created.product_name}'.`)
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Create BOM failed')
    } finally {
      setBusy(false)
    }
  }

  const handleSaveBom = async () => {
    if (!selectedBomId) return
    setBusy(true)
    setMessage(null)
    try {
      const updated = await api.updateBom(selectedBomId, {
        product_name: productName,
        hs_code: hsCode,
        ex_works_price: exWorksPrice > 0 ? exWorksPrice : undefined,
        final_product_value: exWorksPrice > 0 ? exWorksPrice : undefined,
        fob_value: exWorksPrice > 0 ? exWorksPrice : undefined,
        currency,
        components,
      })
      await reload()
      loadBomIntoForm(updated)
      setMessage(`Saved changes to '${updated.product_name}'.`)
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Save failed')
    } finally {
      setBusy(false)
    }
  }

  const handleDeleteBom = async (id: string) => {
    setBusy(true)
    setMessage(null)
    try {
      await api.deleteBom(id)
      const remaining = await reload()
      if (remaining && remaining.length > 0) {
        loadBomIntoForm(remaining[0])
      } else {
        setSelectedBomId('')
        setComponents([])
      }
      setMessage('BOM deleted.')
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Delete failed')
    } finally {
      setBusy(false)
    }
  }

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setBusy(true)
    setMessage(null)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('product_name', productName)
      fd.append('hs_code', hsCode)
      if (exWorksPrice > 0) fd.append('ex_works_price', String(exWorksPrice))
      fd.append('currency', currency)
      const created = await api.uploadBom(fd)
      setMessage(`Uploaded BOM '${created.product_name}' (${created.components.length} components).`)
      await reload()
      loadBomIntoForm(created)
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'BOM upload failed')
    } finally {
      setBusy(false)
    }
  }

  const searchCatalog = async (q: string) => {
    setCatalogQuery(q)
    const rows = await api.searchCatalogComponents(q, 25)
    setCatalogItems(rows)
  }

  const addCatalogItemToBom = (item: CatalogComponent) => {
    setComponents((prev) => [
      ...prev,
      {
        component_name: `${item.mpn || item.component_name} (${item.manufacturer || 'Unknown Mfr'})`,
        mpn: item.mpn || undefined,
        manufacturer: item.manufacturer || undefined,
        hs_code: item.suggested_hs_code || '854239',
        supplier_name: item.suppliers_json?.[0]?.name || undefined,
        supplier_country: undefined,
        country_of_origin: undefined, // Manufacturer country != legal Country of Origin!
        component_cost: item.unit_price ?? null,
        currency: item.currency || 'USD',
        quantity: 1,
        unit: 'pcs',
        manufacturing_process: item.category || undefined,
        origin_status: 'UNKNOWN',
        evidence_reference: `${item.source_dataset} (Mfr country: ${item.manufacturer_country || 'N/A'} — verify CoO)`,
        datasheet_url: item.datasheet_url || undefined,
      },
    ])
    setMessage(`Added catalog part '${item.mpn || item.component_name}'. Note: origin_status set to UNKNOWN (manufacturer country is not legal Country of Origin).`)
  }

  const handleUploadCert = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const fd = new FormData()
    fd.append('file', file)
    fd.append('document_name', certDocName)
    fd.append('certificate_type', certType)
    fd.append('issuing_organization', certIssuer)
    fd.append('country', certCountry)
    fd.append('issue_date', new Date().toISOString().slice(0, 10))
    if (selectedBomId) fd.append('bom_id', selectedBomId)
    await api.uploadEvidence(fd)
    await reloadCerts()
    setMessage(`Attached origin evidence '${certDocName}'.`)
  }

  const updateRow = (idx: number, field: keyof BOMComponent, val: any) => {
    setComponents((prev) => prev.map((row, i) => (i === idx ? { ...row, [field]: val } : row)))
  }

  const applyIllustrativeTemplate = () => {
    const updatedRows = components.map((row, i) => {
      const nameLow = (row.component_name || '').toLowerCase()
      const inferredHs =
        row.hs_code ||
        (nameLow.includes('casing') || nameLow.includes('case') || nameLow.includes('housing')
          ? '392690'
          : nameLow.includes('charger') || nameLow.includes('power') || nameLow.includes('adapter')
          ? '850440'
          : nameLow.includes('drive') || nameLow.includes('cd') || nameLow.includes('optical')
          ? '847170'
          : nameLow.includes('board') || nameLow.includes('pcb')
          ? '853400'
          : '854390')
      const isDomestic =
        i % 2 === 0 ||
        nameLow.includes('casing') ||
        nameLow.includes('case') ||
        nameLow.includes('assembly') ||
        nameLow.includes('other')
      const mass = row.component_mass && row.component_mass > 0 ? row.component_mass : 250
      const draftCost =
        row.component_cost !== null && row.component_cost !== undefined
          ? row.component_cost
          : Math.max(10, Math.round((mass * (currency === 'INR' ? 12 : 0.18)) * 100) / 100)
      const originStatus =
        row.origin_status && row.origin_status !== 'UNKNOWN'
          ? row.origin_status
          : isDomestic
          ? 'ORIGINATING'
          : 'NON_ORIGINATING'
      const coo = row.country_of_origin || (isDomestic ? exportingCountry : 'CN')
      return {
        ...row,
        hs_code: inferredHs,
        supplier_country: row.supplier_country || coo,
        country_of_origin: coo,
        component_cost: draftCost,
        origin_status: originStatus,
        manufacturing_process:
          row.manufacturing_process ||
          (isDomestic ? `Domestic fabrication & testing (${exportingCountry})` : 'Imported sub-assembly'),
      }
    })
    const draftSum = updatedRows.reduce((s, r) => s + (r.component_cost || 0), 0)
    setComponents(updatedRows)
    if (exWorksPrice <= 0) {
      setExWorksPrice(Math.max(100, Math.round(draftSum * 1.45)))
    }
    setVerificationStatus('ILLUSTRATIVE_DEMO')
    setMessage(
      'Applied Illustrative Commercial Draft values (non-official estimates). Review/adjust costs and Countries of Origin, then click Evaluate FTA.'
    )
  }

  const addRow = () => {
    setComponents((prev) => [
      ...prev,
      {
        component_name: 'New Component',
        hs_code: '',
        supplier_country: 'IN',
        country_of_origin: '',
        component_cost: 5000,
        currency,
        quantity: 1,
        unit: 'unit',
        manufacturing_process: '',
        origin_status: 'UNKNOWN',
        evidence_reference: '',
      },
    ])
  }

  const removeRow = (idx: number) => {
    setComponents((prev) => prev.filter((_, i) => i !== idx))
  }

  const handleSaveAndAnalyze = async () => {
    setBusy(true)
    setMessage(null)
    try {
      let targetBomId = selectedBomId
      if (selectedBomId) {
        await api.updateBom(selectedBomId, {
          product_name: productName,
          hs_code: hsCode,
          ex_works_price: exWorksPrice > 0 ? exWorksPrice : undefined,
          final_product_value: exWorksPrice > 0 ? exWorksPrice : undefined,
          fob_value: exWorksPrice > 0 ? exWorksPrice : undefined,
          currency,
          components,
        })
      }
      const analysis = await api.analyzeCompliance(
        targetBomId
          ? {
              bom_id: targetBomId,
              importing_country: importingCountry,
              exporting_country: exportingCountry,
              hs_code: hsCode,
              product_name: productName,
              assessment_date: new Date().toISOString().slice(0, 10),
            }
          : {
              importing_country: importingCountry,
              exporting_country: exportingCountry,
              hs_code: hsCode,
              product_name: productName,
              assessment_date: new Date().toISOString().slice(0, 10),
              bom: {
                product_name: productName,
                hs_code: hsCode,
                final_product_value: exWorksPrice > 0 ? exWorksPrice : undefined,
                ex_works_price: exWorksPrice > 0 ? exWorksPrice : undefined,
                fob_value: exWorksPrice > 0 ? exWorksPrice : undefined,
                currency,
                is_sample: false,
                components,
              },
            }
      )
      await reload()
      navigate(`/compliance?analysisId=${analysis.analysis_id}`)
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Analysis failed')
    } finally {
      setBusy(false)
    }
  }

  const totalCost = components.reduce((s, c) => s + Number(c.component_cost || 0), 0)
  const origCost = components
    .filter((c) => c.origin_status === 'ORIGINATING')
    .reduce((s, c) => s + Number(c.component_cost || 0), 0)
  const nonOrigCost = components
    .filter((c) => c.origin_status === 'NON_ORIGINATING')
    .reduce((s, c) => s + Number(c.component_cost || 0), 0)
  const missingOriginRows = components.filter((c) => c.origin_status === 'UNKNOWN' || !c.country_of_origin)
  const missingCostRows = components.filter((c) => c.component_cost === null || c.component_cost === undefined)

  const origPct = totalCost > 0 ? Math.round((origCost / totalCost) * 1000) / 10 : 0
  const nonOrigPct = totalCost > 0 ? Math.round((nonOrigCost / totalCost) * 1000) / 10 : 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100 tracking-tight">
            Product BOM Repository & Analyzer
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Multi-product BOM management backed by Figshare disassembly data, 791 HuggingFace electronics components, PCB BOMs, and customs-ready templates.
          </p>
        </div>

        {/* Action Toolbar: Upload BOM, Create BOM, Manage BOMs */}
        <div className="flex flex-wrap items-center gap-2">
          <label className="cursor-pointer inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200">
            <Upload className="w-3.5 h-3.5 text-cyan-400" />
            <span>Upload BOM</span>
            <input type="file" accept=".csv,.xlsx,.xls" onChange={handleFileUpload} className="hidden" />
          </label>
          <button
            onClick={() => void handleCreateNewBom()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200"
          >
            <FilePlus2 className="w-3.5 h-3.5 text-teal-400" />
            <span>Create BOM</span>
          </button>
          <button
            onClick={() => setManageMode((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border text-xs font-medium ${
              manageMode
                ? 'bg-cyan-500/15 border-cyan-500/40 text-cyan-300'
                : 'bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200'
            }`}
          >
            <span>Manage BOMs ({boms?.length || 0})</span>
          </button>
          <button
            onClick={() => {
              setShowCatalog((v) => !v)
              if (catalogItems.length === 0) void searchCatalog('')
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-cyan-300"
          >
            <Search className="w-3.5 h-3.5" />
            <span>791-Part Catalog</span>
          </button>
        </div>
      </div>

      {/* Manage BOMs Drawer */}
      {manageMode && boms && (
        <div className="rounded-xl bg-[#0f172a] border border-cyan-500/30 p-5 space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
            Manage Saved & Preloaded BOMs ({boms.length})
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 max-h-72 overflow-y-auto">
            {boms.map((b) => (
              <div
                key={b.bom_id}
                className={`rounded-lg border p-3 text-xs flex flex-col justify-between gap-2 ${
                  b.bom_id === selectedBomId ? 'bg-slate-800/80 border-cyan-500/50' : 'bg-slate-900/70 border-slate-800'
                }`}
              >
                <div>
                  <div className="font-medium text-slate-100">{b.product_name}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    HS <span className="font-mono text-cyan-300">{b.hs_code}</span> · {b.components.length} parts ·{' '}
                    {b.source_dataset || 'User'}
                  </div>
                  <div className="mt-1.5">
                    <StatusBadge value={b.verification_status || 'USER_ENTERED'} />
                  </div>
                </div>
                <div className="flex items-center justify-between pt-2 border-t border-slate-800">
                  <button
                    onClick={() => loadBomIntoForm(b)}
                    className="text-cyan-400 hover:text-cyan-300 font-medium"
                  >
                    Select & Edit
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

      {/* 791-Component Catalog Drawer */}
      {showCatalog && (
        <div className="rounded-xl bg-[#0f172a] border border-slate-700 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
                Electronic Components Supply Chain Catalog (CC BY 4.0 · mdnh/electronic-components-supply-chain)
              </h3>
              <p className="text-[11px] text-slate-400">
                Manufacturer country is informational only and is NEVER treated as legally established Country of Origin.
              </p>
            </div>
            <input
              value={catalogQuery}
              onChange={(e) => void searchCatalog(e.target.value)}
              placeholder="Search MPN, manufacturer, category..."
              className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-xs text-slate-100 w-64"
            />
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5 max-h-64 overflow-y-auto">
            {catalogItems.map((item) => (
              <div key={item.id} className="rounded-lg bg-slate-900 border border-slate-800 p-3 text-xs space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-cyan-300">{item.mpn || item.component_name}</span>
                  <button
                    onClick={() => addCatalogItemToBom(item)}
                    className="px-2 py-0.5 rounded bg-cyan-600 hover:bg-cyan-500 text-slate-950 font-semibold text-[11px]"
                  >
                    + Add
                  </button>
                </div>
                <div className="text-slate-300">
                  {item.manufacturer} · Mfr Country: {item.manufacturer_country || 'N/A'}
                </div>
                <div className="text-[11px] text-slate-400 line-clamp-2">{item.description}</div>
                <div className="font-mono text-[11px] text-slate-400">
                  Price: {item.unit_price !== null && item.unit_price !== undefined ? `$${item.unit_price}` : 'N/A'} · Risk:{' '}
                  {item.risk_score ?? 'N/A'}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Select Sample BOM + Product Header */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
        <div className="grid grid-cols-1 md:grid-cols-6 gap-3">
          <div className="md:col-span-2">
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">
              Select Sample / Saved BOM
            </label>
            <select
              value={selectedBomId}
              onChange={(e) => selectExistingBom(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            >
              {(boms || []).map((b) => (
                <option key={b.bom_id} value={b.bom_id}>
                  [{b.verification_status === 'OFFICIAL_RESEARCH_DATASET' ? 'RESEARCH' : b.verification_status === 'OPEN_SOURCE_HARDWARE_BOM' ? 'PCB' : b.is_sample ? 'DEMO' : 'USER'}] {b.product_name} (HS {b.hs_code})
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-2">
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Product Name</label>
            <input
              value={productName}
              onChange={(e) => setProductName(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </div>

          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Final HS Code</label>
            <input
              value={hsCode}
              onChange={(e) => setHsCode(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-sm font-mono text-cyan-300"
            />
          </div>

          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">
              Ex-Works / FOB ({currency})
            </label>
            <div className="flex gap-1.5">
              <input
                type="number"
                value={exWorksPrice || ''}
                placeholder="Required for RVC"
                onChange={(e) => setExWorksPrice(e.target.value === '' ? 0 : Number(e.target.value))}
                className={`w-full rounded-lg bg-slate-900 border px-2.5 py-2 text-sm font-mono ${
                  exWorksPrice <= 0 ? 'border-amber-500/60 text-amber-300' : 'border-slate-700 text-slate-100'
                }`}
              />
              <select
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
                className="rounded-lg bg-slate-900 border border-slate-700 px-2 py-2 text-xs text-slate-200"
              >
                <option value="INR">INR</option>
                <option value="USD">USD</option>
                <option value="GBP">GBP</option>
                <option value="CNY">CNY</option>
              </select>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-xs">
          <div className="flex items-center gap-2">
            <StatusBadge value={verificationStatus} />
            <span className="text-slate-400">Source: {sourceDataset || 'Custom BOM'}</span>
          </div>
          {selectedBomId && (
            <button
              onClick={() => void handleSaveBom()}
              disabled={busy}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-teal-300"
            >
              <Save className="w-3.5 h-3.5" /> Save / Rename BOM
            </button>
          )}
        </div>
      </div>

      {/* Origin Distribution & Validation Warnings */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-3">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold uppercase tracking-wider text-slate-300">Component Origin Distribution</span>
            <span className="font-mono text-slate-400">
              Total Cost: {totalCost.toLocaleString()} {currency}
            </span>
          </div>
          <div className="h-3 rounded-full bg-slate-800 overflow-hidden flex">
            <div style={{ width: `${origPct}%` }} className="bg-teal-500 transition-all" />
            <div style={{ width: `${nonOrigPct}%` }} className="bg-slate-500 transition-all" />
          </div>
          <div className="flex flex-wrap gap-5 text-xs text-slate-300">
            <span className="flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm bg-teal-500" />
              Originating: <strong className="font-mono">{origPct}%</strong> ({origCost.toLocaleString()} {currency})
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm bg-slate-500" />
              Non-Originating: <strong className="font-mono">{nonOrigPct}%</strong> ({nonOrigCost.toLocaleString()} {currency})
            </span>
          </div>
        </div>

        <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 flex flex-col justify-between gap-3">
          {missingOriginRows.length > 0 || missingCostRows.length > 0 || exWorksPrice <= 0 ? (
            <div className="space-y-2">
              <div className="flex items-start gap-2.5 text-xs text-amber-300">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>
                  Validation warning: {missingOriginRows.length} missing origin, {missingCostRows.length} missing cost
                  {exWorksPrice <= 0 ? ', Ex-Works/FOB value missing' : ''}.{' '}
                  {sourceDataset || verificationStatus === 'OFFICIAL_RESEARCH_DATASET'
                    ? 'Disassembly research BOMs include physical weights only — fill commercial costs, Ex-Works/FOB price, and component origins below before evaluating FTA clearance.'
                    : 'Compliance engine will return INSUFFICIENT DATA if required by the rule.'}
                </span>
              </div>
              {components.length > 0 && (
                <button
                  type="button"
                  onClick={applyIllustrativeTemplate}
                  className="w-full px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-xs font-medium transition-colors"
                >
                  Apply Illustrative Commercial Draft (Fill Missing Costs &amp; Origins)
                </button>
              )}
            </div>
          ) : (
            <div className="flex items-start gap-2.5 text-xs text-teal-300">
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <span>All BOM components have declared origin status, country of origin, and cost.</span>
            </div>
          )}

          <div className="flex items-center gap-2">
            <select
              value={exportingCountry}
              onChange={(e) => setExportingCountry(e.target.value)}
              className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-2 text-xs text-slate-100"
            >
              <option value="IN">From: India (IN)</option>
              <option value="GB">From: UK (GB)</option>
              <option value="CN">From: China (CN)</option>
              <option value="US">From: USA (US)</option>
            </select>
            <select
              value={importingCountry}
              onChange={(e) => setImportingCountry(e.target.value)}
              className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-2 text-xs text-slate-100"
            >
              <option value="GB">To: UK (GB)</option>
              <option value="IN">To: India (IN)</option>
              <option value="US">To: USA (US)</option>
              <option value="CN">To: China (CN)</option>
            </select>
            <button
              onClick={() => void handleSaveAndAnalyze()}
              disabled={busy}
              className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-slate-950 font-semibold text-xs transition-colors"
            >
              <Play className="w-3.5 h-3.5" />
              <span>{busy ? 'Analyzing...' : 'Evaluate FTA'}</span>
            </button>
          </div>
        </div>
      </div>

      {message && (
        <div className="rounded-lg bg-slate-900 border border-cyan-500/30 px-4 py-2.5 text-xs text-cyan-200">{message}</div>
      )}

      {/* Editable Component Table */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            BOM Components ({components.length}) — Supplier Country ≠ Country of Origin
          </span>
          <button
            onClick={addRow}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
          >
            <Plus className="w-3.5 h-3.5" /> Add Component
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900/90 text-slate-400 uppercase tracking-wider border-b border-slate-800">
              <tr>
                <th className="px-3 py-3">Component</th>
                <th className="px-3 py-3">HS Code</th>
                <th className="px-3 py-3">Supplier</th>
                <th className="px-3 py-3">Origin</th>
                <th className="px-3 py-3">Cost ({currency})</th>
                <th className="px-3 py-3">Mass (g)</th>
                <th className="px-3 py-3">Origin Status</th>
                <th className="px-3 py-3">Process / Evidence</th>
                <th className="px-3 py-3"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {components.map((c, idx) => {
                const isMissing = c.origin_status === 'UNKNOWN' || !c.country_of_origin || c.component_cost === null || c.component_cost === undefined
                return (
                  <tr key={idx} className={isMissing ? 'bg-amber-500/5' : 'hover:bg-slate-900/40'}>
                    <td className="px-3 py-2.5">
                      <input
                        value={c.component_name}
                        onChange={(e) => updateRow(idx, 'component_name', e.target.value)}
                        className="w-full bg-slate-900/80 border border-slate-700/80 rounded px-2 py-1 text-slate-100"
                      />
                    </td>
                    <td className="px-3 py-2.5">
                      <input
                        value={c.hs_code || ''}
                        onChange={(e) => updateRow(idx, 'hs_code', e.target.value)}
                        placeholder="HS code"
                        className={`w-24 bg-slate-900/80 border rounded px-2 py-1 font-mono ${
                          !c.hs_code ? 'border-amber-500/60 text-amber-300' : 'border-slate-700/80 text-cyan-300'
                        }`}
                      />
                    </td>
                    <td className="px-3 py-2.5">
                      <input
                        value={c.supplier_country || ''}
                        onChange={(e) => updateRow(idx, 'supplier_country', e.target.value.toUpperCase())}
                        placeholder="CN"
                        className="w-16 bg-slate-900/80 border border-slate-700/80 rounded px-2 py-1 font-mono text-slate-200"
                      />
                    </td>
                    <td className="px-3 py-2.5">
                      <input
                        value={c.country_of_origin || ''}
                        onChange={(e) => updateRow(idx, 'country_of_origin', e.target.value.toUpperCase())}
                        placeholder="NULL"
                        className={`w-16 bg-slate-900/80 border rounded px-2 py-1 font-mono ${
                          !c.country_of_origin ? 'border-amber-500/60 text-amber-300' : 'border-slate-700/80 text-slate-100'
                        }`}
                      />
                    </td>
                    <td className="px-3 py-2.5">
                      <input
                        type="number"
                        value={c.component_cost ?? ''}
                        placeholder="Cost req."
                        onChange={(e) =>
                          updateRow(idx, 'component_cost', e.target.value === '' ? null : Number(e.target.value))
                        }
                        className={`w-24 bg-slate-900/80 border rounded px-2 py-1 font-mono ${
                          c.component_cost === null || c.component_cost === undefined
                            ? 'border-amber-500/60 text-amber-300'
                            : 'border-slate-700/80 text-slate-100'
                        }`}
                      />
                    </td>
                    <td className="px-3 py-2.5 font-mono text-slate-400">
                      {c.component_mass !== null && c.component_mass !== undefined ? `${c.component_mass}g` : '—'}
                    </td>
                    <td className="px-3 py-2.5">
                      <select
                        value={c.origin_status}
                        onChange={(e) => updateRow(idx, 'origin_status', e.target.value)}
                        className="bg-slate-900/80 border border-slate-700/80 rounded px-2 py-1 text-slate-100"
                      >
                        <option value="ORIGINATING">ORIGINATING</option>
                        <option value="NON_ORIGINATING">NON_ORIGINATING</option>
                        <option value="UNKNOWN">UNKNOWN</option>
                      </select>
                      <div className="mt-1">
                        <StatusBadge value={c.origin_status} />
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <input
                        value={c.manufacturing_process || ''}
                        onChange={(e) => updateRow(idx, 'manufacturing_process', e.target.value)}
                        placeholder="Manufacturing process..."
                        className="w-44 bg-slate-900/80 border border-slate-700/80 rounded px-2 py-1 text-slate-300"
                      />
                    </td>
                    <td className="px-3 py-2.5">
                      <button
                        onClick={() => removeRow(idx)}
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

      {/* Origin Evidence & Certificates Manager */}
      <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
            <FileBadge className="w-4 h-4 text-cyan-400" />
            <span>Origin Evidence & Supporting Documents ({certificates?.length || 0})</span>
          </div>
          <span className="text-[11px] text-slate-500">User-uploaded documents are labeled USER_UPLOADED separately from official rulings</span>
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
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Evidence Type</label>
            <select
              value={certType}
              onChange={(e) => setCertType(e.target.value)}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-slate-100"
            >
              <option value="COO">Certificate of Origin (CoO)</option>
              <option value="SUPPLIER_DECLARATION">Supplier Declaration</option>
              <option value="MANUFACTURER_DECLARATION">Manufacturer Declaration</option>
              <option value="COMMERCIAL_INVOICE">Commercial Invoice</option>
              <option value="PRODUCTION_RECORD">Production Record</option>
              <option value="PROCESS_DOCUMENT">Manufacturing Process Doc</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wider text-slate-400 mb-1">Issuing Org</label>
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
            <span>Attach Evidence File</span>
            <input type="file" onChange={handleUploadCert} className="hidden" />
          </label>
        </div>

        {certificates && certificates.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {certificates.map((cert) => (
              <div key={cert.cert_id} className="rounded-lg bg-slate-900 border border-slate-800 p-3 text-xs flex justify-between items-start">
                <div>
                  <div className="font-medium text-slate-200">{cert.document_name}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    {cert.certificate_type} · {cert.issuing_organization} ({cert.country}) · Issued {cert.issue_date}
                  </div>
                </div>
                <StatusBadge value={cert.verification_status} />
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
