import { Suspense } from 'react'
import { BrowserRouter } from 'react-router'
import { ToastProvider } from './components/Toast.jsx'
import AppRoutes from './routes.jsx'

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <Suspense fallback={null}>
          <AppRoutes />
        </Suspense>
      </ToastProvider>
    </BrowserRouter>
  )
}
