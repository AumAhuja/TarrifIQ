import React from 'react'

interface StatusBadgeProps {
  value: string
  className?: string
}

const STYLE_MAP: Record<string, string> = {
  // 5 Canonical Compliance Outcomes
  ELIGIBLE: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  NOT_ELIGIBLE: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  NO_APPLICABLE_FTA: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  INSUFFICIENT_DATA: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  INSUFFICIENT_INFORMATION: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  REQUIRES_HUMAN_REVIEW: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  REQUIRES_HUMAN_VERIFICATION: 'bg-sky-500/15 text-sky-300 border-sky-500/30',

  // Data Freshness & Verification
  CURRENT: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  LIVE_RETRIEVED: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  VERIFIED_LIVE: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  HUMAN_VERIFIED: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  OFFICIAL_DOCUMENT: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  OFFICIAL_RESEARCH_DATASET: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  OPEN_SOURCE_HARDWARE_BOM: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  ILLUSTRATIVE_DEMO: 'bg-slate-600/25 text-slate-300 border-slate-500/40',
  IN_FORCE: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  MANUALLY_IMPORTED: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  USER_UPLOADED: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  USER_ENTERED: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  CACHED: 'bg-slate-500/20 text-slate-300 border-slate-500/30',
  CACHED_OFFICIAL: 'bg-slate-500/20 text-slate-300 border-slate-500/30',
  EXTRACTED_REQUIRES_REVIEW: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  CANNOT_PARSE_MANUAL_REVIEW: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  AWAITING_VERIFICATION: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  UNVERIFIED: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  STALE: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  BLOCKED_OR_RESTRICTED: 'bg-orange-500/15 text-orange-300 border-orange-500/30',
  SOURCE_ERROR: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  FAILED: 'bg-rose-500/15 text-rose-300 border-rose-500/30',

  // BOM enrichment & validation workflow states
  PENDING_UPLOAD: 'bg-slate-600/25 text-slate-300 border-slate-500/40',
  ANALYZING: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  NEEDS_USER_INPUT: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  VALIDATION_FAILED: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
  READY_FOR_COMPLIANCE: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
  EVALUATED: 'bg-teal-500/15 text-teal-300 border-teal-500/30',

  // Cell validation statuses
  GREEN: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
  VALID: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
  RED: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
  MISSING_REQUIRED: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
  INVALID: 'bg-rose-500/20 text-rose-200 border-rose-500/45',
  YELLOW: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
  OPTIONAL_MISSING: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
  VERIFIED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
  COMPLETE: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  PARTIALLY_COMPLETE: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  USER_PROVIDED: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  SUPPLIER_VERIFIED: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  OFFICIAL_SOURCE: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  AI_EXTRACTED: 'bg-sky-500/15 text-sky-300 border-sky-500/30',

  // BOM origin statuses
  ORIGINATING: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  DECLARED: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  DECLARED_TEST: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  NON_ORIGINATING: 'bg-slate-600/25 text-slate-300 border-slate-500/40',
  UNKNOWN: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  PASS: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  FAIL: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  NOT_APPLICABLE: 'bg-slate-700/30 text-slate-400 border-slate-600/30',
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ value, className = '' }) => {
  const key = (value || '').toUpperCase()
  const style = STYLE_MAP[key] || 'bg-slate-700/40 text-slate-300 border-slate-600/40'
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-medium tracking-wide uppercase ${style} ${className}`}
    >
      {value.replace(/_/g, ' ')}
    </span>
  )
}

export function formatTimestamp(ts?: string | null): string {
  if (!ts) return 'Never'
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ts
  return d.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export const COUNTRY_NAMES: Record<string, string> = {
  IN: 'India',
  CN: 'China',
  GB: 'United Kingdom',
  US: 'United States',
  JP: 'Japan',
  DE: 'Germany',
  KR: 'South Korea',
  TW: 'Taiwan',
}
