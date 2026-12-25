import React from 'react'
import { ShieldCheck, ShieldAlert, ShieldX } from 'lucide-react'
import { GroundingCoverage } from '../../types/query'
import { cn } from '../../lib/utils'

interface CoverageBadgeProps {
  coverage: GroundingCoverage
  className?: string
}

export const CoverageBadge: React.FC<CoverageBadgeProps> = ({ coverage, className }) => {
  switch (coverage) {
    case 'supported':
      return (
        <span
          className={cn(
            'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-emerald-950/60 text-emerald-300 border border-emerald-800/80',
            className
          )}
          title="Answer is directly supported by evidence in indexed notes"
        >
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
          Supported by Notes
        </span>
      )
    case 'partial':
      return (
        <span
          className={cn(
            'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-amber-950/60 text-amber-300 border border-amber-800/80',
            className
          )}
          title="Answer is partially supported with some inferences or knowledge gaps"
        >
          <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
          Partially Supported
        </span>
      )
    case 'no_evidence_found':
    default:
      return (
        <span
          className={cn(
            'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-slate-900 text-slate-300 border border-slate-800',
            className
          )}
          title="No direct evidence found in indexed notes for this question"
        >
          <ShieldX className="w-3.5 h-3.5 text-slate-500" />
          No Direct Evidence
        </span>
      )
  }
}
