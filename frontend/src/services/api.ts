import type {
  Agreement,
  BOM,
  CatalogComponent,
  ComplianceAnalysis,
  CorridorStatus,
  CountryInfo,
  CurrencyRate,
  DashboardSummary,
  DataSource,
  DatasetRegistryEntry,
  GraphResponse,
  OriginCertificate,
  OriginRule,
  TariffChangeLog,
  TariffRecord,
} from '../types'

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      ...(options?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(options?.headers || {}),
    },
  })
  if (!res.ok) {
    let msg = `HTTP ${res.status}`
    try {
      const err = await res.json()
      msg = err.detail || JSON.stringify(err)
    } catch {
      msg = await res.text()
    }
    throw new Error(msg)
  }
  return res.json()
}

export const api = {
  health: () => request<Record<string, any>>('/health'),
  countries: () => request<CountryInfo[]>('/countries'),
  dashboardSummary: () => request<DashboardSummary>('/dashboard/summary'),

  searchTariffs: (params: {
    importing_country?: string
    exporting_country?: string
    hs_code?: string
    query?: string
    include_historical?: boolean
  }) => {
    const qs = new URLSearchParams()
    if (params.importing_country) qs.set('importing_country', params.importing_country)
    if (params.exporting_country) qs.set('exporting_country', params.exporting_country)
    if (params.hs_code) qs.set('hs_code', params.hs_code)
    if (params.query) qs.set('query', params.query)
    if (params.include_historical) qs.set('include_historical', 'true')
    return request<TariffRecord[]>(`/tariffs/search?${qs.toString()}`)
  },

  refreshTariff: (payload: {
    importing_country: string
    exporting_country?: string
    hs_code: string
    live_fetch?: boolean
  }) =>
    request<{
      source_id: string
      success: boolean
      status: string
      error_message?: string | null
      records_saved: number
      changes_detected: number
      records: TariffRecord[]
    }>('/tariffs/refresh', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  tariffHistory: (hsCode?: string, importingCountry?: string) => {
    const qs = new URLSearchParams()
    if (hsCode) qs.set('hs_code', hsCode)
    if (importingCountry) qs.set('importing_country', importingCountry)
    return request<{ snapshots: TariffRecord[]; changes: TariffChangeLog[] }>(
      `/tariffs/history?${qs.toString()}`
    )
  },

  listAgreements: (importingCountry?: string, exportingCountry?: string) => {
    const qs = new URLSearchParams()
    if (importingCountry) qs.set('importing_country', importingCountry)
    if (exportingCountry) qs.set('exporting_country', exportingCountry)
    return request<Agreement[]>(`/agreements?${qs.toString()}`)
  },

  getAgreementRules: (agreementId: string, hsCode?: string) => {
    const qs = new URLSearchParams()
    if (hsCode) qs.set('hs_code', hsCode)
    return request<OriginRule[]>(`/agreements/${agreementId}/rules?${qs.toString()}`)
  },

  listBoms: (search?: string) => {
    const qs = new URLSearchParams()
    if (search) qs.set('search', search)
    return request<BOM[]>(`/bom?${qs.toString()}`)
  },

  searchCatalogComponents: (q?: string, limit = 30) => {
    const qs = new URLSearchParams()
    if (q) qs.set('q', q)
    qs.set('limit', String(limit))
    return request<CatalogComponent[]>(`/bom/catalog/components?${qs.toString()}`)
  },

  createBom: (payload: Partial<BOM>) =>
    request<BOM>('/bom', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateBom: (bomId: string, payload: Partial<BOM>) =>
    request<BOM>(`/bom/${bomId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  deleteBom: (bomId: string) =>
    request<{ status: string; bom_id: string }>(`/bom/${bomId}`, {
      method: 'DELETE',
    }),

  uploadBom: (formData: FormData) =>
    request<BOM>('/bom/upload', {
      method: 'POST',
      body: formData,
    }),

  listCorridors: () => request<CorridorStatus[]>('/compliance/corridors'),

  listAnalyses: () => request<ComplianceAnalysis[]>('/compliance'),

  analyzeCompliance: (payload: {
    bom_id?: string
    bom?: Partial<BOM>
    importing_country: string
    exporting_country: string
    hs_code: string
    product_name?: string
    agreement_id?: string
    rvc_method_override?: string
    assessment_date?: string
  }) =>
    request<ComplianceAnalysis>('/compliance/analyze', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getAnalysis: (analysisId: string) =>
    request<ComplianceAnalysis & { report: Record<string, any> }>(`/compliance/${analysisId}`),

  listCurrencyRates: () => request<CurrencyRate[]>('/currency/rates'),
  refreshCurrencyRates: () => request<Record<string, any>>('/currency/refresh', { method: 'POST' }),

  listEvidence: (bomId?: string) => {
    const qs = new URLSearchParams()
    if (bomId) qs.set('bom_id', bomId)
    return request<OriginCertificate[]>(`/evidence?${qs.toString()}`)
  },
  createEvidence: (payload: Partial<OriginCertificate>) =>
    request<OriginCertificate>('/evidence', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  uploadEvidence: (formData: FormData) =>
    request<OriginCertificate>('/evidence/upload', {
      method: 'POST',
      body: formData,
    }),
  deleteEvidence: (certId: string) =>
    request<{ status: string }>(`/evidence/${certId}`, { method: 'DELETE' }),

  getFullGraph: () => request<GraphResponse>('/graph'),
  getProductGraph: (productId: string) =>
    request<GraphResponse>(`/graph/product/${encodeURIComponent(productId)}`),
  getNodeSubgraph: (nodeId: string, depth = 2) =>
    request<GraphResponse>(`/graph/node/${encodeURIComponent(nodeId)}?depth=${depth}`),

  listSources: () => request<DataSource[]>('/sources'),
  refreshSource: (sourceId: string, hsCode = '850760') =>
    request<Record<string, any>>(`/sources/${sourceId}/refresh?hs_code=${encodeURIComponent(hsCode)}`, {
      method: 'POST',
    }),
  importOfficialDocument: (formData: FormData) =>
    request<Record<string, any>>('/sources/import-document', {
      method: 'POST',
      body: formData,
    }),

  listDatasets: () => request<DatasetRegistryEntry[]>('/sources/datasets'),
  checkDataset: (datasetId: string) =>
    request<Record<string, any>>(`/sources/datasets/${datasetId}/check`, { method: 'POST' }),
  fetchDataset: (datasetId: string) =>
    request<Record<string, any>>(`/sources/datasets/${datasetId}/fetch`, { method: 'POST' }),
  validateDataset: (datasetId: string) =>
    request<Record<string, any>>(`/sources/datasets/${datasetId}/validate`, { method: 'POST' }),
  getDatasetFileInfo: (datasetId: string) =>
    request<Record<string, any>>(`/sources/datasets/${datasetId}/file`),
}
