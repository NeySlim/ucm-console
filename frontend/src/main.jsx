import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/preflight.css'
import './styles/tokens.css'
import './styles/fonts.css'
import './styles/primitives.css'
import './styles/console.css'
import './i18n/index.js'
import { applyTheme } from './shell/theme.js'
import { installBackForwardGuard } from './auth/history.js'
import App from './App.jsx'

applyTheme()
installBackForwardGuard()

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>
)
