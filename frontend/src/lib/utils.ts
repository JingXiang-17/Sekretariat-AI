import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString('en-MY', { day: 'numeric', month: 'short', year: 'numeric' })
}

export const DOC_TYPE_LABELS: Record<string, string> = {
  kertas_kerja: 'Kertas Kerja',
  minit_mesyuarat: 'Minit Mesyuarat',
  budget_tracker: 'Budget Tracker',
  other: 'Other Document',
}

export function docTypeLabel(t: string): string {
  return DOC_TYPE_LABELS[t] ?? t
}
