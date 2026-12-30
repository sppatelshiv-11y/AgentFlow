import { CheckCircle2, Circle, CircleAlert, Clock3, LoaderCircle, RotateCcw, XCircle } from 'lucide-react'
import type { Status } from '../types'

const STATUS_ICONS = {completed:CheckCircle2,queued:Clock3,running:LoaderCircle,recovering:RotateCcw,failed:CircleAlert,cancelled:XCircle}
export function StatusBadge({status}:{status:Status}) {
  const Icon=STATUS_ICONS[status]
  return <span className={'status-badge status-'+status}><Icon size={13} className={status==='running'?'spin':''} aria-hidden="true"/>{status[0].toUpperCase()+status.slice(1)}</span>
}
export function StatusDot({status}:{status:Status}) {
  return status==='queued'?<Circle size={12} className="status-dot queued" aria-hidden="true"/>:<span className={'status-dot '+status} aria-hidden="true"/>
}
