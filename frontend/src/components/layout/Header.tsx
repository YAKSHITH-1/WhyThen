import React from 'react'
import { Sparkles } from 'lucide-react'

interface HeaderProps {
  title: string
  subtitle?: string
  actions?: React.ReactNode
}

export const Header: React.FC<HeaderProps> = ({ title, subtitle, actions }) => {
  return (
    <header className="h-16 px-6 sm:px-8 border-b border-slate-800/80 bg-slate-950/80 backdrop-blur-xl flex items-center justify-between sticky top-0 z-30">
      <div>
        <h2 className="text-sm sm:text-base font-semibold text-white tracking-wide flex items-center gap-2">
          {title}
        </h2>
        {subtitle && <p className="text-xs text-slate-400 mt-0.5">{subtitle}</p>}
      </div>

      <div className="flex items-center gap-3">
        {actions}
        <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-900/80 text-slate-300 text-xs font-mono border border-slate-800">
          <Sparkles className="w-3.5 h-3.5 text-blue-400" />
          <span>Local Privacy Active</span>
        </div>
      </div>
    </header>
  )
}
