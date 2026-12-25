import React from 'react'
import { AlertTriangle, X } from 'lucide-react'

interface ConfirmModalProps {
  isOpen: boolean
  title: string
  message: string
  confirmText?: string
  cancelText?: string
  variant?: 'danger' | 'warning' | 'primary'
  onConfirm: () => void
  onCancel: () => void
}

export const ConfirmModal: React.FC<ConfirmModalProps> = ({
  isOpen,
  title,
  message,
  confirmText = 'Confirm',
  cancelText = 'Cancel',
  variant = 'primary',
  onConfirm,
  onCancel,
}) => {
  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
      <div className="w-full max-w-md bg-slate-900 rounded-xl shadow-2xl border border-slate-800 overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2 text-slate-100">
            {variant !== 'primary' && (
              <AlertTriangle
                className={`w-4 h-4 ${variant === 'danger' ? 'text-rose-400' : 'text-amber-400'}`}
              />
            )}
            <h3 className="font-semibold text-sm">{title}</h3>
          </div>
          <button
            onClick={onCancel}
            className="text-slate-400 hover:text-slate-200 p-1 rounded-md transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5">
          <p className="text-sm text-slate-300 leading-relaxed">{message}</p>
        </div>

        <div className="flex items-center justify-end gap-2.5 px-5 py-3.5 bg-slate-950/60 border-t border-slate-800">
          <button
            onClick={onCancel}
            className="btn-secondary !text-xs !py-1.5 !px-3"
          >
            {cancelText}
          </button>
          <button
            onClick={onConfirm}
            className={
              variant === 'danger'
                ? 'btn-danger !text-xs !py-1.5 !px-3'
                : 'btn-primary !text-xs !py-1.5 !px-3'
            }
          >
            {confirmText}
          </button>
        </div>
      </div>
    </div>
  )
}
