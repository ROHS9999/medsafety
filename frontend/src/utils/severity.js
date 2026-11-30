import { Info, CircleAlert, TriangleAlert, OctagonAlert } from 'lucide-react'
const L = {
  danger: { cls: 'bg-dangerbg text-danger', Icon: OctagonAlert }, warning: { cls: 'bg-warningbg text-warning', Icon: TriangleAlert },
  caution: { cls: 'bg-cautionbg text-caution', Icon: CircleAlert }, info: { cls: 'bg-infobg text-info', Icon: Info },
}
export function severityLevel(text = '') {
  const t = text.toLowerCase()
  if (t.includes('major') || t.includes('avoid') || t.startsWith('allergy')) return 'danger'
  if (t.includes('moderate') || t.includes('caution')) return 'warning'
  if (t.includes('minor') || t.includes('check') || t.includes('timing')) return 'caution'
  return 'info'
}
export const severityStyle = (text) => L[severityLevel(text)]
