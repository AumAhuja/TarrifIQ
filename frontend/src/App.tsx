import React from 'react'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/layout/AppShell'
import { Dashboard } from './pages/Dashboard'
import { TariffExplorer } from './pages/TariffExplorer'
import { BOMAnalyzer } from './pages/BOMAnalyzer'
import { ComplianceReport } from './pages/ComplianceReport'
import { KnowledgeGraph } from './pages/KnowledgeGraph'
import { DataSources } from './pages/DataSources'

export function App() {
  return (
    <BrowserRouter>
      <AppShell>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/tariffs" element={<TariffExplorer />} />
          <Route path="/bom" element={<BOMAnalyzer />} />
          <Route path="/compliance" element={<ComplianceReport />} />
          <Route path="/graph" element={<KnowledgeGraph />} />
          <Route path="/sources" element={<DataSources />} />
        </Routes>
      </AppShell>
    </BrowserRouter>
  )
}

export default App
