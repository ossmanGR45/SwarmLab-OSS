import { createRoot } from 'react-dom/client'
import './styles.css'
import DecisionReplay from './DecisionReplay'

createRoot(document.getElementById('replay')!).render(
  <div className="container">
    <div className="brand"><span className="brand-mark" aria-hidden="true" /><h1>SwarmLab</h1></div>
    <DecisionReplay />
  </div>,
)
