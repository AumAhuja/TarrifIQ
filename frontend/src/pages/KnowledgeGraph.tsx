import React, { useEffect, useMemo, useState } from 'react'
import { Share2, RefreshCw } from 'lucide-react'
import { api } from '../services/api'
import type { GraphEdge, GraphNode, GraphResponse } from '../types'

const LABEL_COLORS: Record<string, string> = {
  Product: '#06b6d4',
  Country: '#3b82f6',
  HSCode: '#14b8a6',
  Component: '#f59e0b',
  Supplier: '#a855f7',
  FTA: '#10b981',
  TariffRate: '#38bdf8',
  OriginRule: '#f43f5e',
  SourceDocument: '#64748b',
  LegalClause: '#ec4899',
  ManufacturingProcess: '#eab308',
}

export const KnowledgeGraph: React.FC = () => {
  const [graph, setGraph] = useState<GraphResponse | null>(null)
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null)
  const [mode, setMode] = useState<'product' | 'full'>('product')
  const [loading, setLoading] = useState(true)

  const loadGraph = async (viewMode: 'product' | 'full') => {
    setLoading(true)
    try {
      const res = viewMode === 'product' ? await api.getProductGraph('sample') : await api.getFullGraph()
      setGraph(res)
      if (res.nodes.length > 0) {
        const prod = res.nodes.find((n) => n.label === 'Product') || res.nodes[0]
        setSelectedNode(prod)
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadGraph(mode)
  }, [mode])

  const focusNode = async (node: GraphNode) => {
    setSelectedNode(node)
    try {
      const sub = await api.getNodeSubgraph(node.id, 2)
      if (sub.nodes.length > 0) {
        setGraph(sub)
      }
    } catch {
      // keep current graph
    }
  }

  // Deterministic radial/layered layout
  const positioned = useMemo(() => {
    const nodes = graph?.nodes.slice(0, 65) || []
    const width = 880
    const height = 540
    const cx = width / 2
    const cy = height / 2

    const groups: Record<string, GraphNode[]> = {}
    nodes.forEach((n) => {
      groups[n.label] = groups[n.label] || []
      groups[n.label].push(n)
    })

    const coords: Record<string, { x: number; y: number }> = {}
    const labels = Object.keys(groups)
    labels.forEach((lbl, gIdx) => {
      const list = groups[lbl]
      const ringRadius = lbl === 'Product' ? 0 : 120 + (gIdx % 3) * 70
      list.forEach((node, idx) => {
        if (ringRadius === 0 && list.length === 1) {
          coords[node.id] = { x: cx, y: cy }
        } else {
          const angle = ((gIdx * 0.7 + (idx / Math.max(1, list.length)) * Math.PI * 2) % (Math.PI * 2))
          coords[node.id] = {
            x: Math.max(48, Math.min(width - 48, cx + Math.cos(angle) * ringRadius * 1.45)),
            y: Math.max(40, Math.min(height - 40, cy + Math.sin(angle) * ringRadius * 0.95)),
          }
        }
      })
    })
    return { nodes, coords, width, height }
  }, [graph])

  const connectedEdges: GraphEdge[] = useMemo(() => {
    if (!selectedNode || !graph) return []
    return graph.edges.filter((e) => e.source === selectedNode.id || e.target === selectedNode.id)
  }, [selectedNode, graph])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-100 tracking-tight">Knowledge Graph Explorer</h1>
          <p className="text-sm text-slate-400 mt-1">
            Explore relationships connecting Products, BOM Components, Countries, FTAs, Tariffs, Origin Rules & Legal Clauses.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setMode('product')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
              mode === 'product'
                ? 'bg-cyan-500/15 border-cyan-500/40 text-cyan-300'
                : 'bg-slate-900 border-slate-700 text-slate-300'
            }`}
          >
            EV Battery Subgraph
          </button>
          <button
            onClick={() => setMode('full')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
              mode === 'full'
                ? 'bg-cyan-500/15 border-cyan-500/40 text-cyan-300'
                : 'bg-slate-900 border-slate-700 text-slate-300'
            }`}
          >
            All Nodes
          </button>
          <button
            onClick={() => void loadGraph(mode)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Reload
          </button>
        </div>
      </div>

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-3 text-xs">
        {Object.entries(LABEL_COLORS).map(([lbl, col]) => (
          <span key={lbl} className="inline-flex items-center gap-1.5 px-2 py-1 rounded bg-slate-900 border border-slate-800 text-slate-300">
            <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: col }} />
            {lbl}
          </span>
        ))}
        {graph && (
          <span className="ml-auto font-mono text-[11px] text-slate-400">
            Backend: {graph.backend} · {graph.nodes.length} nodes · {graph.edges.length} edges
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Interactive SVG Canvas */}
        <div className="lg:col-span-2 rounded-xl bg-[#0f172a] border border-slate-800/90 p-3 overflow-hidden">
          {loading ? (
            <div className="h-[520px] flex items-center justify-center text-sm text-slate-400">
              Loading Knowledge Graph...
            </div>
          ) : (
            <svg viewBox={`0 0 ${positioned.width} ${positioned.height}`} className="w-full h-[540px] bg-[#090e1a] rounded-lg">
              {graph?.edges.map((e, idx) => {
                const s = positioned.coords[e.source]
                const t = positioned.coords[e.target]
                if (!s || !t) return null
                const isSelectedEdge =
                  selectedNode && (e.source === selectedNode.id || e.target === selectedNode.id)
                return (
                  <g key={idx}>
                    <line
                      x1={s.x}
                      y1={s.y}
                      x2={t.x}
                      y2={t.y}
                      stroke={isSelectedEdge ? '#22d3ee' : '#334155'}
                      strokeWidth={isSelectedEdge ? 1.8 : 1}
                      strokeOpacity={isSelectedEdge ? 0.9 : 0.45}
                    />
                    {isSelectedEdge && (
                      <text
                        x={(s.x + t.x) / 2}
                        y={(s.y + t.y) / 2 - 4}
                        fill="#94a3b8"
                        fontSize="8"
                        textAnchor="middle"
                      >
                        {e.type}
                      </text>
                    )}
                  </g>
                )
              })}

              {positioned.nodes.map((node) => {
                const pos = positioned.coords[node.id]
                if (!pos) return null
                const fill = LABEL_COLORS[node.label] || '#64748b'
                const isSelected = selectedNode?.id === node.id
                const display =
                  node.properties.name ||
                  node.properties.short_name ||
                  node.properties.code ||
                  node.properties.rule_id ||
                  node.properties.title ||
                  node.label
                return (
                  <g
                    key={node.id}
                    onClick={() => void focusNode(node)}
                    className="cursor-pointer"
                  >
                    <circle
                      cx={pos.x}
                      cy={pos.y}
                      r={isSelected ? 14 : 10}
                      fill={fill}
                      fillOpacity={0.88}
                      stroke={isSelected ? '#ffffff' : '#0f172a'}
                      strokeWidth={isSelected ? 2.5 : 1.5}
                    />
                    <text
                      x={pos.x}
                      y={pos.y + 21}
                      fill="#cbd5e1"
                      fontSize="9"
                      textAnchor="middle"
                    >
                      {String(display).slice(0, 22)}
                    </text>
                  </g>
                )
              })}
            </svg>
          )}
        </div>

        {/* Node Inspector Panel */}
        <div className="rounded-xl bg-[#0f172a] border border-slate-800/90 p-5 space-y-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
            <Share2 className="w-4 h-4 text-cyan-400" />
            <span>Node & Relationship Inspector</span>
          </div>

          {selectedNode ? (
            <div className="space-y-4 text-xs">
              <div className="rounded-lg bg-slate-900 border border-slate-800 p-3.5 space-y-1.5">
                <div className="inline-block px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 font-medium">
                  {selectedNode.label}
                </div>
                <div className="font-mono text-[11px] text-slate-400 break-all">{selectedNode.id}</div>
                <div className="pt-2 space-y-1">
                  {Object.entries(selectedNode.properties).map(([k, v]) => (
                    <div key={k} className="flex justify-between gap-2 border-b border-slate-800/70 pb-1">
                      <span className="text-slate-400">{k}</span>
                      <span className="text-slate-200 font-mono text-right break-all">{String(v)}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <div className="text-[11px] uppercase tracking-wider text-slate-400 mb-2">
                  Connected Relationships ({connectedEdges.length})
                </div>
                <div className="space-y-1.5 max-h-56 overflow-y-auto">
                  {connectedEdges.map((e, i) => (
                    <div key={i} className="rounded bg-slate-900/80 border border-slate-800 px-2.5 py-1.5 text-[11px]">
                      <span className="font-mono text-cyan-300">{e.type}</span>{' '}
                      <span className="text-slate-400">
                        → {e.source === selectedNode.id ? e.target : e.source}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {graph?.qualification_paths && graph.qualification_paths.length > 0 && (
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-slate-400 mb-1.5">
                    Qualification Evidence Paths
                  </div>
                  <ul className="space-y-1 text-[11px] text-slate-300 list-disc list-inside">
                    {graph.qualification_paths.map((p, i) => (
                      <li key={i}>{p}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <div className="text-xs text-slate-500">Click any node in the graph to inspect its relationships.</div>
          )}
        </div>
      </div>
    </div>
  )
}
