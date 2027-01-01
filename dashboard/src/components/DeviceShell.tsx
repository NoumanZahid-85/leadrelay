import { lazy, Suspense, type ReactNode } from 'react'

const ThreeDevice = lazy(() => import('./ThreeDevice'))

export function DeviceShell({
  children,
  active,
  stopped,
}: {
  children: ReactNode
  active: boolean
  stopped: boolean
}) {
  return (
    <Suspense
      fallback={
        <div className="phone" aria-label="Message preview">
          <div className="phone-edge" />
          {children}
        </div>
      }
    >
      <ThreeDevice active={active} stopped={stopped}>
        {children}
      </ThreeDevice>
    </Suspense>
  )
}
