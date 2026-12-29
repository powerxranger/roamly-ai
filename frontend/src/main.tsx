import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { SharedTripPage } from './components/SharedTripPage'
import './index.css'

const shareMatch = window.location.pathname.match(/^\/share\/([^/]+)\/?$/)
let sharedToken: string | null = null
if (shareMatch) {
  try {
    sharedToken = decodeURIComponent(shareMatch[1])
  } catch {
    // Malformed percent-encoding should render the unavailable state, not crash.
    sharedToken = ''
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {sharedToken !== null ? <SharedTripPage token={sharedToken} /> : <App />}
  </React.StrictMode>,
)
