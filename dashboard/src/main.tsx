import React from 'react'
import ReactDOM from 'react-dom/client'
const lab = import.meta.env.DEV && new URLSearchParams(location.search).has('lab')
const App = React.lazy(() => (lab ? import('./App') : import('./Inbox')))
import '@fontsource-variable/manrope'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <React.Suspense fallback="Opening LeadRelay...">
      <App />
    </React.Suspense>
  </React.StrictMode>,
)
