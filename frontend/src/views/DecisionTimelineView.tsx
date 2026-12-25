import React, { useState } from 'react'
import {
  GitBranch,
  Calendar,
  Search,
  Filter,
  CheckCircle,
  HelpCircle,
  Clock,
  Sparkles,
  GitCommit,
  ExternalLink,
  AlertCircle,
  RefreshCw,
} from 'lucide-react'
import { Header } from '../components/layout/Header'
import { CardSkeleton } from '../components/common/LoadingSkeleton'
import { CitationDrawer } from '../components/common/CitationDrawer'
import { EmptyState } from '../components/common/EmptyState'
import { decisionService } from '../services/decisionService'
import { DecisionTimelineResponse } from '../types/decision'
import { SourceCitation } from '../types/query'
import { formatDate, extractErrorMessage } from '../lib/utils'

export const DecisionTimelineView: React.FC = () => {
  const [topic, setTopic] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [timelineData, setTimelineData] = useState<DecisionTimelineResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Drawer
  const [selectedCitation, setSelectedCitation] = useState<SourceCitation | null>(null)

  // Quick topics for immediate testing
  const quickTopics = [
    'Database Choice',
    'Frontend Framework',
    'Retrieval Strategy',
    'Embedding Model',
  ]

  const handleFetchTimeline = async (customTopic?: string) => {
    const t = (customTopic || topic).trim()
    if (!t) return

    setLoading(true)
    setError(null)
    try {
      const data = await decisionService.getTimeline(
        t,
        dateFrom || undefined,
        dateTo || undefined
      )
      setTimelineData(data)
    } catch (err) {
      setError(extractErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const getRelationBadge = (relation: string) => {
    switch (relation.toLowerCase()) {
      case 'supersedes':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-medium bg-purple-950/60 text-purple-300 border border-purple-800/80">
            <GitCommit className="w-3 h-3" />
            Supersedes
          </span>
        )
      case 'revises':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-medium bg-amber-950/60 text-amber-300 border border-amber-800/80">
            <Clock className="w-3 h-3" />
            Revises
          </span>
        )
      case 'confirms':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-medium bg-emerald-950/60 text-emerald-300 border border-emerald-800/80">
            <CheckCircle className="w-3 h-3" />
            Confirms
          </span>
        )
      case 'unfinished_plan':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-medium bg-slate-900 text-slate-300 border border-slate-700">
            <Clock className="w-3 h-3 text-slate-400" />
            Unfinished Plan
          </span>
        )
      case 'proposal':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-medium bg-sky-950/60 text-sky-300 border border-sky-800/80">
            <HelpCircle className="w-3 h-3 text-sky-400" />
            Proposal
          </span>
        )
      case 'initial_choice':
      default:
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-medium bg-blue-950/60 text-blue-300 border border-blue-800/80">
            <Sparkles className="w-3 h-3 text-blue-400" />
            Initial Choice
          </span>
        )
    }
  }

  return (
    <div className="flex-1 flex flex-col min-w-0 bg-[#07090e] text-slate-100">
      <Header
        title="Decision Timeline"
        subtitle="Chronological visualization of technical decisions, their reasoning, and subsequent changes"
      />

      <div className="p-6 sm:p-8 max-w-5xl mx-auto w-full space-y-6">
        {/* Search & Topic Box */}
        <div className="bg-slate-900/60 border border-slate-800/80 rounded-xl p-5 shadow-xs">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              handleFetchTimeline()
            }}
            className="space-y-3"
          >
            <div className="flex flex-col sm:flex-row gap-2.5">
              <div className="relative flex-1">
                <input
                  type="text"
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  placeholder="Enter decision topic (e.g. 'Database choice', 'Frontend framework', 'FastAPI')..."
                  className="w-full pl-9 pr-4 py-2 text-xs bg-slate-950 border border-slate-800 rounded-lg focus:outline-none focus:border-slate-700 transition-colors text-white placeholder:text-slate-500"
                />
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2.5" />
              </div>

              <div className="flex gap-2">
                <input
                  type="date"
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                  title="Date From"
                  className="text-xs p-2 bg-slate-950 border border-slate-800 rounded-lg text-slate-300"
                />
                <input
                  type="date"
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                  title="Date To"
                  className="text-xs p-2 bg-slate-950 border border-slate-800 rounded-lg text-slate-300"
                />
                <button
                  type="submit"
                  disabled={loading || !topic.trim()}
                  className="btn-primary !py-2 !px-4 shrink-0"
                >
                  {loading ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      <span>Reconstructing...</span>
                    </>
                  ) : (
                    <>
                      <GitBranch className="w-3.5 h-3.5" />
                      <span>Trace Decisions</span>
                    </>
                  )}
                </button>
              </div>
            </div>

            {/* Quick Suggestions */}
            <div className="flex items-center gap-1.5 pt-1 flex-wrap">
              <span className="text-[11px] font-medium text-slate-500 font-mono">Popular Topics:</span>
              {quickTopics.map((qt) => (
                <button
                  key={qt}
                  type="button"
                  onClick={() => {
                    setTopic(qt)
                    handleFetchTimeline(qt)
                  }}
                  className="btn-secondary !py-1 !px-2.5 !text-[11px]"
                >
                  {qt}
                </button>
              ))}
            </div>
          </form>
        </div>

        {/* Error Alert */}
        {error && (
          <div className="p-4 bg-rose-950/40 border border-rose-800 rounded-xl text-xs text-rose-300 flex items-center gap-2.5">
            <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
            <span>Could not reconstruct timeline: {error}</span>
          </div>
        )}

        {/* Loading State */}
        {loading && (
          <div className="space-y-4">
            <CardSkeleton />
            <CardSkeleton />
          </div>
        )}

        {/* Empty State */}
        {!loading && !timelineData && (
          <EmptyState
            icon={GitBranch}
            title="Trace the evolution of your choices"
            description="Enter a topic above to reconstruct a chronological narrative showing why choices were made, what alternatives were considered, and when decisions changed."
          />
        )}

        {/* Timeline Results */}
        {!loading && timelineData && (
          <div className="space-y-6">
            {/* Topic Summary Card */}
            <div className="p-5 bg-slate-900/80 border border-purple-900/50 rounded-xl space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-purple-400 font-mono">
                  Topic Synthesis: {timelineData.topic}
                </span>
                <span className="text-xs text-slate-400 font-mono">
                  {timelineData.timeline.length} Decision Point(s)
                </span>
              </div>
              <p className="text-sm text-slate-200 leading-relaxed font-sans">
                {timelineData.summary}
              </p>
            </div>

            {/* Vertical Timeline Stream */}
            {timelineData.timeline.length === 0 ? (
              <div className="p-8 text-center bg-slate-900/40 border border-slate-800 rounded-xl text-slate-400 text-xs">
                No recorded decisions or milestones found for topic "{timelineData.topic}".
              </div>
            ) : (
              <div className="relative pl-6 sm:pl-8 border-l-2 border-slate-800 space-y-6 my-6">
                {timelineData.timeline.map((item, index) => (
                  <div key={index} className="relative group">
                    {/* Circle Node */}
                    <div className="absolute -left-[31px] sm:-left-[39px] top-2 w-3.5 h-3.5 rounded-full bg-slate-900 border-2 border-purple-500 shadow-xs" />

                    <div className="p-5 bg-slate-900/60 border border-slate-800/80 rounded-xl shadow-xs space-y-3">
                      {/* Top Bar: Date & Status */}
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-2.5">
                        <div className="flex items-center gap-2">
                          <Calendar className="w-4 h-4 text-slate-500" />
                          <span className="text-xs font-semibold text-white font-mono">
                            {formatDate(item.event_date)}
                          </span>
                        </div>
                        {getRelationBadge(item.status_or_relation)}
                      </div>

                      {/* Decision Details */}
                      <div>
                        <h4 className="text-sm font-semibold text-white mb-1">
                          {item.decision}
                        </h4>
                        {item.chosen_option && (
                          <div className="text-xs text-slate-400 font-medium mb-2">
                            Chosen Option:{' '}
                            <span className="font-mono text-purple-300 bg-purple-950/60 px-2 py-0.5 rounded border border-purple-900/60">
                              {item.chosen_option}
                            </span>
                          </div>
                        )}
                        {item.rationale && (
                          <div className="p-3 bg-slate-950/60 rounded-lg border border-slate-800/80 text-xs text-slate-300 leading-relaxed font-sans">
                            <span className="font-semibold text-slate-200">Why: </span>
                            {item.rationale}
                          </div>
                        )}
                      </div>

                      {/* Citations List */}
                      {item.citations && item.citations.length > 0 && (
                        <div className="pt-2 border-t border-slate-800/80">
                          <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider block mb-1.5 font-mono">
                            Source Grounding
                          </span>
                          <div className="flex flex-wrap gap-1.5">
                            {item.citations.map((cite, cIdx) => (
                              <button
                                key={cite.chunk_id || cIdx}
                                onClick={() => setSelectedCitation(cite)}
                                className="btn-secondary !py-1 !px-2.5 !text-xs !bg-slate-950"
                              >
                                <ExternalLink className="w-3 h-3 text-slate-400" />
                                <span className="font-medium truncate max-w-xs">
                                  {cite.title || cite.source_path.split(/[\\/]/).pop()}
                                </span>
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Unresolved Questions */}
            {timelineData.unresolved_questions && timelineData.unresolved_questions.length > 0 && (
              <div className="p-5 bg-amber-950/30 border border-amber-900/60 rounded-xl space-y-2">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-400">
                  <HelpCircle className="w-4 h-4 text-amber-400" />
                  <span>Unresolved Questions & Pending Ambiguities</span>
                </div>
                <ul className="list-disc list-inside space-y-1 text-xs text-slate-300 pl-1">
                  {timelineData.unresolved_questions.map((q, qIdx) => (
                    <li key={qIdx}>{q}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Citation Detail Drawer */}
      <CitationDrawer
        citation={selectedCitation}
        onClose={() => setSelectedCitation(null)}
      />
    </div>
  )
}
