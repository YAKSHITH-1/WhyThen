import React from 'react'
import { DocumentStatus } from '../../types/document'
import { cn } from '../../lib/utils'

interface StatusBadgeProps {
  status: DocumentStatus
  className?: string
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status, className }) => {
  const styles: Record<DocumentStatus, string> = {
    indexed: 'bg-emerald-950/50 text-emerald-300 border-emerald-800/60',
    modified: 'bg-blue-950/50 text-blue-300 border-blue-800/60',
    removed: 'bg-amber-950/50 text-amber-300 border-amber-800/60',
    failed: 'bg-rose-950/50 text-rose-300 border-rose-800/60',
  }

  const labels: Record<DocumentStatus, string> = {
    indexed: 'Indexed',
    modified: 'Modified',
    removed: 'Removed',
    failed: 'Failed',
  }

  return (
    <span
      className={cn(
        'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-mono font-medium border uppercase tracking-wider',
        styles[status] || styles.indexed,
        className
      )}
    >
      {labels[status] || status}
    </span>
  )
}
