import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { SharedTripPage } from './components/SharedTripPage'
import './index.css'

const shareMatch = window.location.pathname.match(/^\/share\/([^/]+)\/?$/)
const sharedToken = shareMatch ? decodeURIComponent(shareMatch[1]) : null

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {sharedToken ? <SharedTripPage token={sharedToken} /> : <App />}
  </React.StrictMode>,
)
