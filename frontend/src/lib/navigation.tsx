/**
 * Directional page transitions + real back stack.
 *
 * - DirectionContext: "forward" | "back" — pages animate slide-left on forward
 *   nav and slide-right on back nav (opposite directions).
 * - useNavDirection(): wrap navigate() calls; depth-based heuristic decides
 *   direction, and an explicit goBack() pops the in-app history stack so the
 *   browser back button / phone back gesture lands on the previous activity
 *   instead of being hijacked.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import type { NavDirection } from './direction'

export type { NavDirection } from './direction'

interface DirectionState {
  direction: NavDirection
  setDirection: (d: NavDirection) => void
}

const DirectionCtx = createContext<DirectionState>({ direction: 'forward', setDirection: () => {} })

/** Route depth: how "deep" in the workflow a page is (higher = deeper). */
function routeDepth(pathname: string): number {
  const table: [RegExp, number][] = [
    [/^\/(audit|create|events|help|recovery)\/?$/, 0],
    [/^\/events\/[^/]+\/documents$/, 1],
    [/^\/events\/[^/]+\/verify$/, 2],
    [/^\/events\/[^/]+\/audit$/, 3],
    [/^\/events\/[^/]+\/generate/, 3],
    [/^\/create\/.+/, 1],
  ]
  for (const [re, d] of table) {
    if (re.test(pathname)) return d
  }
  return 0
}

export function DirectionProvider({ children }: { children: ReactNode }) {
  const [direction, setDirection] = useState<NavDirection>('forward')
  return (
    <DirectionCtx.Provider value={{ direction, setDirection }}>
      {children}
    </DirectionCtx.Provider>
  )
}

export function useNavDirection(): NavDirection {
  return useContext(DirectionCtx).direction
}

export function useDirectionalNavigate() {
  const navigate = useNavigate()
  const location = useLocation()
  const { setDirection } = useContext(DirectionCtx)
  const stackRef = useRef<string[]>([])

  useEffect(() => {
    const stack = stackRef.current
    if (stack[stack.length - 1] !== location.pathname) {
      const idx = stack.lastIndexOf(location.pathname)
      if (idx >= 0) {
        // returning to an earlier page via browser back: pop everything after it
        stack.length = idx + 1
        setDirection('back')
      } else {
        stack.push(location.pathname)
        setDirection('forward')
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname])

  const navigateTo = useCallback(
    (to: string) => {
      const depthFrom = routeDepth(location.pathname)
      const depthTo = routeDepth(to)
      setDirection(depthTo >= depthFrom ? 'forward' : 'back')
      navigate(to)
    },
    [navigate, location.pathname, setDirection],
  )

  /** Pop the in-app stack; falls back to the Audit home. */
  const goBack = useCallback(() => {
    const stack = stackRef.current
    stack.pop() // current page
    const prev = stack[stack.length - 1]
    if (prev) {
      setDirection('back')
      stack.pop()
      navigate(prev)
    } else {
      setDirection('back')
      navigate('/audit')
    }
  }, [navigate, setDirection])

  return { navigateTo, goBack }
}

/** Intercept the browser/phone back button: if we have in-app history, use it. */
export function useBackStackPopState(active = true) {
  const { goBack } = useDirectionalNavigate()
  useEffect(() => {
    if (!active) return
    const onPop = () => {
      // Push a guard state back so the user never exits the app accidentally;
      // then navigate in-app.
      window.history.pushState(null, '', window.location.href)
      goBack()
    }
    window.history.pushState(null, '', window.location.href)
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [active, goBack])
}

export function usePageTransition(): string {
  const direction = useNavDirection()
  return direction === 'back'
    ? 'animate-[slide-in-back_0.2s_ease-out]'
    : 'animate-[slide-in-forward_0.2s_ease-out]'
}
