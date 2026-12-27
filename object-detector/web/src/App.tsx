import { useEffect, useState } from 'react'
import { Home } from './components/Home.tsx'
import { Labeller } from './components/Labeller.tsx'

// Two screens, told apart by the hash: #/ and #/project/<id>/<position>.
export function App() {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const changed = () => setHash(location.hash)
    addEventListener('hashchange', changed)
    return () => removeEventListener('hashchange', changed)
  }, [])
  const open = /^#\/project\/(\d+)\/(\d+)$/.exec(hash)
  return open ? (
    <Labeller key={open[1]} projectId={Number(open[1])} position={Number(open[2])} />
  ) : (
    <Home />
  )
}
