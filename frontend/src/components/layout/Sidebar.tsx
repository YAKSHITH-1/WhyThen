import React, { useEffect, useState } from 'react'
import { NavLink } from 'react-router-dom'
import {
  LayoutDashboard,
  MessageSquareText,
  GitBranch,
  FolderArchive,
  Settings,
  Cpu,
  Database,
  CheckCircle2,
  AlertCircle,
} from 'lucide-react'
import { cn } from '../../lib/utils'
import { dashboardService } from '../../services/dashboardService'
import { HealthStatusResponse } from '../../types/dashboard'
import logoMark from '../../assets/logo-mark.png'

interface SidebarProps {
  className?: string
}

export const Sidebar: React.FC<SidebarProps> = ({ className }) => {
  const [health, setHealth] = useState<HealthStatusResponse | null>(null)

  useEffect(() => {
    let mounted = true
    const checkHealth = async () => {
      try {
        const data = await dashboardService.getHealth()
        if (mounted) setHealth(data)
      } catch {
        if (mounted) {
          setHealth({
            status: 'error',
            app: 'WhyThen',
            version: '0.1.0',
            database: 'offline',
            ollama: 'offline',
          })
        }
      }
    }
    checkHealth()
    const interval = setInterval(checkHealth, 30000)
    return () => {
      mounted = false
      clearInterval(interval)
    }
  }, [])

  const navItems = [
    {
      to: '/',
      label: 'Dashboard',
      icon: LayoutDashboard,
      description: 'System overview & search',
    },
    {
      to: '/ask',
      label: 'Ask WhyThen',
      icon: MessageSquareText,
      description: 'Grounded memory QA',
    },
    {
      to: '/timeline',
      label: 'Decision Timeline',
      icon: GitBranch,
      description: 'Reasoning & evolution',
    },
    {
      to: '/sources',
      label: 'Knowledge Sources',
      icon: FolderArchive,
      description: 'Files & indexing status',
    },
    {
      to: '/settings',
      label: 'Settings',
      icon: Settings,
      description: 'LLM & RAG parameters',
    },
  ]

  return (
    <aside
      className={cn(
        'w-64 bg-slate-900 text-slate-300 flex flex-col justify-between border-r border-slate-800 flex-shrink-0 h-screen sticky top-0',
        className
      )}
    >
      {/* Brand Header */}
      <div>
        <div className="px-5 py-4 border-b border-slate-800/80">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[#f9faf4] border border-slate-700/80 flex items-center justify-center overflow-hidden p-1 shadow-xs flex-shrink-0">
              <img src={logoMark} alt="WhyThen Logo" className="w-full h-full object-contain" />
            </div>
            <div>
              <h1 className="text-sm font-semibold text-white tracking-wide flex items-center gap-1.5">
                WhyThen
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                  MVP
                </span>
              </h1>
              <p className="text-[11px] text-slate-400 leading-tight">
                Personal Decision Assistant
              </p>
            </div>
          </div>
        </div>

        {/* Navigation Links */}
        <nav className="p-2.5 space-y-1">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors',
                  isActive
                    ? 'bg-slate-800 text-white border border-slate-700 shadow-xs'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40 border border-transparent'
                )
              }
            >
              {({ isActive }) => (
                <>
                  <item.icon
                    className={cn(
                      'w-4 h-4 flex-shrink-0 transition-colors',
                      isActive ? 'text-blue-400' : 'text-slate-500'
                    )}
                  />
                  <div className="flex flex-col text-left">
                    <span className={cn(isActive && 'font-medium text-white')}>{item.label}</span>
                  </div>
                </>
              )}
            </NavLink>
          ))}
        </nav>
      </div>

      {/* Health & Engine Status Bar */}
      <div className="p-3.5 border-t border-slate-800/80 bg-slate-950/60">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-[11px] px-2 py-1 rounded bg-slate-900/60 border border-slate-800/60">
            <span className="flex items-center gap-1.5 text-slate-400">
              <Database className="w-3.5 h-3.5 text-slate-500" />
              SQLite DB
            </span>
            <span
              className={cn(
                'flex items-center gap-1 font-medium capitalize text-[10px]',
                health?.database === 'connected' ? 'text-emerald-400' : 'text-rose-400'
              )}
            >
              {health?.database === 'connected' ? (
                <>
                  <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                  Connected
                </>
              ) : (
                <>
                  <AlertCircle className="w-3 h-3 text-rose-400" />
                  {health?.database || 'offline'}
                </>
              )}
            </span>
          </div>

          <div className="flex items-center justify-between text-[11px] px-2 py-1 rounded bg-slate-900/60 border border-slate-800/60">
            <span className="flex items-center gap-1.5 text-slate-400">
              <Cpu className="w-3.5 h-3.5 text-slate-500" />
              Ollama Engine
            </span>
            <span
              className={cn(
                'flex items-center gap-1 font-medium capitalize text-[10px]',
                health?.ollama === 'connected' ? 'text-emerald-400' : 'text-amber-400'
              )}
            >
              {health?.ollama === 'connected' ? (
                <>
                  <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                  Connected
                </>
              ) : (
                <>
                  <AlertCircle className="w-3 h-3 text-amber-400" />
                  {health?.ollama || 'offline'}
                </>
              )}
            </span>
          </div>
        </div>

        <div className="mt-2.5 pt-2 border-t border-slate-800/60 text-[10px] text-slate-500 font-mono flex items-center justify-between">
          <span>Local-First RAG</span>
          <span>v{health?.version || '0.1.0'}</span>
        </div>
      </div>
    </aside>
  )
}
