import React from 'react'
import { FileText, Calendar, ExternalLink } from 'lucide-react'
import { SourceCitation } from '../../types/query'
import { formatDate } from '../../lib/utils'

interface CitationCardProps {
  citation: SourceCitation
  index?: number
  onClick?: (citation: SourceCitation) => void
}

export const CitationCard: React.FC<CitationCardProps> = ({ citation, index, onClick }) => {
  const displayDate = citation.event_date || citation.document_date
  const scorePercent = Math.round((citation.score || 0) * 100)

  return (
    <div
      onClick={() => onClick?.(citation)}
      className="group relative flex flex-col justify-between p-3.5 bg-slate-900/80 border border-slate-800 hover:border-slate-700 rounded-lg transition-colors cursor-pointer text-left shadow-xs"
    >
      <div>
        <div className="flex items-center justify-between gap-2 mb-1.5">
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="flex-shrink-0 flex items-center justify-center w-5 h-5 rounded bg-slate-800 border border-slate-700 text-slate-300 text-[10px] font-mono font-semibold">
              {index !== undefined ? index + 1 : '§'}
            </span>
            <FileText className="w-3.5 h-3.5 text-slate-400 flex-shrink-0" />
            <span
              className="text-xs font-semibold text-white truncate"
              title={citation.title || citation.source_path}
            >
              {citation.title || citation.source_path.split(/[\\/]/).pop()}
            </span>
          </div>
          {scorePercent > 0 && (
            <span
              className="text-[10px] font-mono font-medium text-blue-400 bg-blue-950/60 px-1.5 py-0.5 rounded border border-blue-900/60 flex-shrink-0"
              title={`Relevance score: ${citation.score.toFixed(3)}`}
            >
              {scorePercent}% match
            </span>
          )}
        </div>

        {citation.heading && (
          <p className="text-[11px] font-medium text-slate-400 mb-1.5 truncate">
            {citation.heading}
          </p>
        )}

        <p className="text-xs text-slate-300 line-clamp-3 leading-relaxed font-sans bg-slate-950/60 p-2.5 rounded border border-slate-800/80">
          "{citation.excerpt}"
        </p>
      </div>

      <div className="flex items-center justify-between mt-2.5 pt-2 border-t border-slate-800 text-[11px] text-slate-400">
        <div className="flex items-center gap-1">
          <Calendar className="w-3 h-3 text-slate-500" />
          <span>{displayDate ? formatDate(displayDate) : 'No date'}</span>
        </div>
        <span className="text-slate-400 group-hover:text-blue-400 flex items-center gap-1 transition-colors text-[11px]">
          <span>Inspect</span>
          <ExternalLink className="w-3 h-3" />
        </span>
      </div>
    </div>
  )
}
