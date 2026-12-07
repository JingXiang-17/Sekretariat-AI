/**
 * Kokonut-style interactive upload dropzone + Watermelon-style mode pills.
 * Local Tailwind + motion implementations matching those registry patterns
 * (external registry fetch is 404/offline in this environment).
 */
import { useRef, useState, type DragEvent, type ReactNode } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { CheckCircle2, FileUp, UploadCloud } from 'lucide-react'
import { cn } from '../lib/utils'

// ---------- Upload dropzone ----------

interface UploadDropzoneProps {
  onFiles: (files: File[]) => void
  accept?: string
  multiple?: boolean
  disabled?: boolean
  hint?: ReactNode
  uploading?: boolean
  progress?: number
  'aria-label'?: string
}

export function UploadDropzone({
  onFiles,
  accept,
  multiple = true,
  disabled,
  hint,
  uploading,
  progress,
  'aria-label': ariaLabel,
}: UploadDropzoneProps) {
  const [dragging, setDragging] = useState(false)
  const [done, setDone] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const depth = useRef(0)

  function handleDrop(e: DragEvent) {
    e.preventDefault()
    depth.current = 0
    setDragging(false)
    if (!disabled) onFiles(Array.from(e.dataTransfer.files))
  }

  function handleDragEnter(e: DragEvent) {
    e.preventDefault()
    depth.current += 1
    if (!disabled) setDragging(true)
  }

  function handleDragLeave(e: DragEvent) {
    e.preventDefault()
    depth.current -= 1
    if (depth.current <= 0) setDragging(false)
  }

  return (
    <motion.div
      role="button"
      tabIndex={disabled ? -1 : 0}
      aria-label={ariaLabel ?? 'Upload files'}
      className={cn(
        'relative flex w-full cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors duration-150',
        dragging
          ? 'border-amber-400 bg-amber-50/70 scale-[1.01]'
          : 'border-stone-300 bg-white hover:border-stone-400 hover:bg-stone-50/60',
        disabled && 'pointer-events-none opacity-60',
      )}
      onClick={() => inputRef.current?.click()}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          inputRef.current?.click()
        }
      }}
      onDrop={handleDrop}
      onDragOver={(e) => e.preventDefault()}
      onDragEnter={handleDragEnter}
      onDragLeave={handleDragLeave}
      animate={{ scale: dragging ? 1.01 : 1 }}
      transition={{ duration: 0.15, ease: 'easeOut' }}
    >
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        multiple={multiple}
        hidden
        onChange={(e) => {
          onFiles(Array.from(e.target.files ?? []))
          setDone(true)
          window.setTimeout(() => setDone(false), 1500)
          e.target.value = ''
        }}
      />
      <AnimatePresence mode="wait" initial={false}>
        {uploading ? (
          <motion.div
            key="uploading"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
            className="flex flex-col items-center gap-2"
          >
            <div className="h-10 w-10 animate-spin rounded-full border-2 border-amber-400 border-t-transparent" />
            <p className="text-sm font-medium text-stone-700">Extracting…</p>
            <div className="mt-1 h-1.5 w-56 overflow-hidden rounded-full bg-stone-200">
              <motion.div
                className="h-full bg-amber-500"
                animate={{ width: `${Math.round((progress ?? 0) * 100)}%` }}
                transition={{ duration: 0.2 }}
              />
            </div>
          </motion.div>
        ) : (
          <motion.div
            key="idle"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
            className="flex flex-col items-center gap-2"
          >
            {done ? (
              <CheckCircle2 className="h-9 w-9 text-emerald-500" />
            ) : (
              <motion.span
                animate={{ y: dragging ? -3 : 0 }}
                transition={{ duration: 0.18, ease: 'easeOut' }}
              >
                {dragging ? (
                  <FileUp className="h-9 w-9 text-amber-500" />
                ) : (
                  <UploadCloud className="h-9 w-9 text-stone-400" />
                )}
              </motion.span>
            )}
            {hint ?? (
              <p className="text-sm font-medium text-stone-700">
                Drag &amp; drop files, or{' '}
                <span className="text-stone-900 underline decoration-stone-300 underline-offset-2">
                  browse
                </span>
              </p>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  )
}

// ---------- Mode pills (Watermelon-style sliding indicator) ----------

export interface ModePillOption<T extends string> {
  value: T
  label: string
  icon?: ReactNode
}

export function ModePills<T extends string>({
  options,
  value,
  onChange,
  className,
  layoutId = 'mode-pill-indicator',
}: {
  options: ModePillOption<T>[]
  value: T
  onChange: (v: T) => void
  className?: string
  layoutId?: string
}) {
  return (
    <div
      role="tablist"
      className={cn(
        'inline-flex items-center gap-1 rounded-lg border border-stone-200 bg-white p-1',
        className,
      )}
    >
      {options.map((o) => {
        const active = o.value === value
        return (
          <button
            key={o.value}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(o.value)}
            className="relative rounded-md px-3 py-2 text-xs font-medium transition-colors duration-150 min-h-[36px]"
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                className="absolute inset-0 rounded-md bg-stone-900"
                transition={{ type: 'spring', stiffness: 500, damping: 40 }}
              />
            )}
            <span
              className={cn(
                'relative z-10 inline-flex items-center gap-1.5 whitespace-nowrap',
                active ? 'text-white' : 'text-stone-500 hover:text-stone-900',
              )}
            >
              {o.icon}
              {o.label}
            </span>
          </button>
        )
      })}
    </div>
  )
}
