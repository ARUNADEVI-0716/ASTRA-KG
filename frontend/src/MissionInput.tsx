import { useEffect, useId, useState } from 'react'
import { api, type Node } from './api'

const fictional = import.meta.env.VITE_ASTRA_FICTIONAL_DEMO === 'true'
export const missionExamples = fictional
  ? ['Fictional Survey Arc', 'Fictional Relay Arc']
  : ['Mars Climate Orbiter', 'Chandrayaan-2', 'Chandrayaan-3', 'Rosetta', 'Juice']
export const subsystemExample = fictional ? 'Fictional Arc Guidance' : 'Navigation'

export function MissionInput({ value, onChange, required, useIds, id, placeholder, suggestions = true }: {
  value: string; onChange: (value: string) => void; required?: boolean
  useIds?: boolean; id?: string; placeholder?: string; suggestions?: boolean
}) {
  const list = useId()
  const [matches, setMatches] = useState<Node[]>([])
  useEffect(() => {
    const query = value.trim()
    if (!suggestions || query.length < 2 || /^(astra-|reviewed-|demo-|edge-)/.test(query)) return
    let active = true
    const timer = window.setTimeout(() => {
      void api.search(query).then((result) => {
        if (active) setMatches(result.data.matches.slice(0, 8))
      }).catch(() => {
        if (active) setMatches([])
      })
    }, 400)
    return () => { active = false; window.clearTimeout(timer) }
  }, [suggestions, value])
  const filtered = matches.filter((node) => value.trim() && node.name.toLowerCase().includes(value.trim().toLowerCase()))
  const options = useIds ? filtered : [...new Set([...filtered.map((node) => node.name),
    ...missionExamples.filter((name) => name.toLowerCase().includes(value.trim().toLowerCase()))])]
  return <>
    <input id={id} list={suggestions ? list : undefined} value={value} onChange={(event) => {
      setMatches([])
      onChange(event.target.value)
    }} required={required} maxLength={160} placeholder={placeholder} />
    {suggestions && <datalist id={list}>{options.map((option) => typeof option === 'string'
      ? <option key={option} value={option} />
      : <option key={option.node_id} value={option.node_id} label={option.name} />)}</datalist>}
  </>
}
