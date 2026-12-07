import {
  forwardRef,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
} from 'react'
import { cn } from '../lib/utils'

// ---------- Button ----------

type ButtonVariant = 'default' | 'outline' | 'ghost' | 'danger' | 'gold'
type ButtonSize = 'sm' | 'md' | 'lg' | 'icon'

const buttonVariants: Record<ButtonVariant, string> = {
  default:
    'bg-stone-900 text-white hover:bg-stone-800 disabled:bg-stone-300 disabled:text-stone-500 shadow-sm',
  outline:
    'border border-stone-300 bg-white text-stone-700 hover:bg-stone-50 disabled:text-stone-400 disabled:bg-stone-50 disabled:border-stone-200',
  ghost: 'text-stone-600 hover:bg-stone-100 hover:text-stone-900 disabled:text-stone-400',
  danger: 'bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300 shadow-sm',
  gold: 'bg-amber-500 text-stone-950 hover:bg-amber-400 disabled:bg-amber-200 disabled:text-amber-100/70 shadow-sm',
}

const buttonSizes: Record<ButtonSize, string> = {
  sm: 'h-8 px-3 text-xs gap-1.5',
  md: 'h-9 px-4 text-sm gap-2',
  lg: 'h-11 px-6 text-sm gap-2',
  icon: 'h-9 w-9',
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = 'default', size = 'md', ...props }, ref) => (
    <button
      ref={ref}
      className={cn(
        'inline-flex items-center justify-center rounded-lg font-medium transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500/60 focus-visible:ring-offset-1',
        'disabled:cursor-not-allowed disabled:opacity-70',
        buttonVariants[variant],
        buttonSizes[size],
        className,
      )}
      {...props}
    />
  ),
)
Button.displayName = 'Button'

// ---------- Badge ----------

type BadgeTone = 'neutral' | 'amber' | 'green' | 'red' | 'blue' | 'stone'

const badgeTones: Record<BadgeTone, string> = {
  neutral: 'bg-stone-100 text-stone-600 ring-stone-200',
  amber: 'bg-amber-50 text-amber-700 ring-amber-200',
  green: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  red: 'bg-red-50 text-red-700 ring-red-200',
  blue: 'bg-sky-50 text-sky-700 ring-sky-200',
  stone: 'bg-stone-800 text-stone-100 ring-stone-700',
}

export function Badge({
  tone = 'neutral',
  className,
  children,
  ...props
}: HTMLAttributes<HTMLSpanElement> & { tone?: BadgeTone; children: ReactNode }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset whitespace-nowrap',
        badgeTones[tone],
        className,
      )}
      {...props}
    >
      {children}
    </span>
  )
}

// ---------- Card ----------

export function Card({ className, children, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn('rounded-xl border border-stone-200 bg-white shadow-sm', className)}
      {...props}
    >
      {children}
    </div>
  )
}

// ---------- Input / Textarea ----------

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => (
    <input
      ref={ref}
      className={cn(
        'h-9 w-full rounded-lg border border-stone-300 bg-white px-3 text-sm text-stone-900',
        'placeholder:text-stone-400 focus:outline-none focus:ring-2 focus:ring-amber-500/50 focus:border-amber-400',
        'disabled:bg-stone-50 disabled:text-stone-500',
        className,
      )}
      {...props}
    />
  ),
)
Input.displayName = 'Input'

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...props }, ref) => (
    <textarea
      ref={ref}
      className={cn(
        'w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900',
        'placeholder:text-stone-400 focus:outline-none focus:ring-2 focus:ring-amber-500/50 focus:border-amber-400',
        'disabled:bg-stone-50 disabled:text-stone-500',
        className,
      )}
      {...props}
    />
  ),
)
Textarea.displayName = 'Textarea'

// ---------- Empty state ----------

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-stone-300 bg-stone-50/50 px-6 py-14 text-center">
      {icon && <div className="text-stone-400">{icon}</div>}
      <div>
        <p className="font-medium text-stone-700">{title}</p>
        {description && (
          <p className="mt-1 max-w-sm text-sm text-stone-500">{description}</p>
        )}
      </div>
      {action}
    </div>
  )
}

// ---------- Spinner ----------

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        'inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent',
        className,
      )}
      aria-label="loading"
      role="status"
    />
  )
}

// ---------- Primary CTA (Kokonut-style shimmer + press detent) ----------

export function PrimaryCTA({
  className,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      className={cn(
        'group relative inline-flex min-h-[44px] items-center justify-center gap-2 overflow-hidden',
        'rounded-lg bg-amber-500 px-6 text-sm font-semibold text-stone-950 shadow-sm',
        'transition-all duration-150 ease-out',
        'hover:bg-amber-400 hover:shadow-md active:translate-y-px active:shadow-none',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500/60 focus-visible:ring-offset-1',
        'disabled:cursor-not-allowed disabled:bg-amber-200 disabled:text-amber-100/70 disabled:shadow-none disabled:active:translate-y-0',
        className,
      )}
      {...props}
    >
      {/* shimmer sweep on hover */}
      <span
        aria-hidden
        className="pointer-events-none absolute inset-0 -translate-x-full bg-gradient-to-r from-transparent via-white/40 to-transparent transition-transform duration-500 ease-out group-hover:translate-x-full"
      />
      {children}
    </button>
  )
}
