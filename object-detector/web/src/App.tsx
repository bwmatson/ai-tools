import { useEffect, useState } from 'react'
import { Home } from './components/Home.tsx'
import { JobDetail, Jobs } from './components/Jobs.tsx'
import { Labeller } from './components/Labeller.tsx'
import { Models } from './components/Models.tsx'
import { LeaveDraft } from './components/LeaveDraft.tsx'
import { NavBar } from './components/NavBar.tsx'
import { openDraft, type Draft } from './drafts.ts'
import { moved, parseRoute } from './route.ts'

// Told apart by the hash: #/, #/project/<id>/<position>, #/models, #/jobs and
// #/jobs/<id>. See route.ts for the project filter.
export function App() {
  const [hash, setHash] = useState(location.hash)
  // Set while asking whether to leave a photo with a draft. The page stays as it is
  // meanwhile, though the address has changed: that covers links and the back button.
  const [leaving, setLeaving] = useState<Draft>()
  useEffect(() => {
    const changed = () => {
      const draft = location.hash === hash ? undefined : openDraft()
      setLeaving(draft)
      if (!draft) setHash(location.hash)
    }
    addEventListener('hashchange', changed)
    return () => removeEventListener('hashchange', changed)
  }, [hash])
  // Replaced, so that back doesn't bounce.
  useEffect(() => {
    const to = moved(hash)
    if (to) location.replace(to)
  }, [hash])
  return (
    <div className="flex h-full flex-col">
      <NavBar hash={hash} />
      <div className="min-h-0 grow overflow-auto">
        <Page hash={hash} />
      </div>
      {leaving && (
        <LeaveDraft
          draft={leaving}
          onLeave={() => {
            setLeaving(undefined)
            setHash(location.hash)
          }}
          onStay={() => {
            setLeaving(undefined)
            history.replaceState(null, '', hash || '#/')
          }}
        />
      )}
    </div>
  )
}

function Page({ hash }: { hash: string }) {
  const { path, project, kind } = parseRoute(hash)
  const open = /^#\/project\/(\d+)\/(\d+)$/.exec(path)
  const job = /^#\/jobs\/(\d+)$/.exec(path)
  if (job) return <JobDetail key={job[1]} jobId={Number(job[1])} />
  if (path === '#/jobs') return <Jobs projectId={project} kind={kind} />
  if (path === '#/models') return <Models projectId={project} />
  if (moved(hash)) return null
  return open ? (
    <Labeller key={open[1]} projectId={Number(open[1])} position={Number(open[2])} />
  ) : (
    <Home />
  )
}
