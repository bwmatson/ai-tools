import { useEffect, useState } from 'react'
import { Home } from './components/Home.tsx'
import { Labeller } from './components/Labeller.tsx'
import { Model } from './components/Model.tsx'

// Told apart by the hash: #/, #/project/<id>/<position> and #/project/<id>/model.
export function App() {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const changed = () => setHash(location.hash)
    addEventListener('hashchange', changed)
    return () => removeEventListener('hashchange', changed)
  }, [])
  const open = /^#\/project\/(\d+)\/(\d+)$/.exec(hash)
  const model = /^#\/project\/(\d+)\/model$/.exec(hash)
  if (model) return <Model key={model[1]} projectId={Number(model[1])} />
  return open ? (
    <Labeller key={open[1]} projectId={Number(open[1])} position={Number(open[2])} />
  ) : (
    <Home />
  )
}
