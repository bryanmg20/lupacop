import { lazy, Suspense } from 'react'
import { createBrowserRouter, RouterProvider } from 'react-router'
import { Layout } from './components/Layout'
import { HealthProvider } from './hooks/useHealth'
import { Home } from './pages/Home'

const Investigate = lazy(() => import('./pages/Investigate'))
const HowItWorks = lazy(() => import('./pages/HowItWorks'))
const NotFound = lazy(() => import('./pages/NotFound'))

function PageFallback() {
  return (
    <div className="mx-auto max-w-5xl space-y-4 px-5 py-16" aria-busy="true" aria-label="Cargando">
      <div className="skeleton h-8 w-2/3" />
      <div className="skeleton h-4 w-full" />
      <div className="skeleton h-4 w-5/6" />
    </div>
  )
}

const withSuspense = (el: React.ReactNode) => <Suspense fallback={<PageFallback />}>{el}</Suspense>

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { index: true, element: <Home /> },
      { path: 'investigar', element: withSuspense(<Investigate />) },
      { path: 'como-funciona', element: withSuspense(<HowItWorks />) },
      { path: '*', element: withSuspense(<NotFound />) },
    ],
  },
])

export function App() {
  return (
    <HealthProvider>
      <RouterProvider router={router} />
    </HealthProvider>
  )
}
