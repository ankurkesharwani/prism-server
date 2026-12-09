/**
 * Entry point: index.html loads this file, which mounts <App> into <div id="root">.
 *
 * StrictMode only matters during development (`npm run dev`): it runs effects
 * twice to expose missing cleanups. It has no effect on the production build.
 */
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
