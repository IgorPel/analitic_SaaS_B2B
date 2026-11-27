import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import './index.css'
import App from './App.jsx'

const CACHE_ENABLE = !['0', 'false', 'no'].includes(
  String(import.meta.env.VITE_CACHE_ENABLE ?? 'true').trim().toLowerCase()
)

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: CACHE_ENABLE ? 5 * 60 * 1000 : 0,
      gcTime: CACHE_ENABLE ? 5 * 60 * 1000 : 0,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
)
