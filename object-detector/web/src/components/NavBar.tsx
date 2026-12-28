import { useEffect, useState } from 'react'
import { api } from '../api.ts'
import { active } from '../jobs.ts'
import { ThemeToggle } from './ThemeToggle.tsx'

// The links across the top of every page; `hash` says which one we are on.
export function NavBar({ hash }: { hash: string }) {
  const [activeJobs, setActiveJobs] = useState(0)

  useEffect(() => {
    const count = () =>
      api.jobs().then(
        (jobs) => setActiveJobs(jobs.filter(active).length),
        () => {},
      )
    void count()
    const timer = window.setInterval(count, 5000)
    return () => clearInterval(timer)
  }, [])

  const onJobs = hash.startsWith('#/jobs')
  const onModels = hash.startsWith('#/models')
  const link = (href: string, here: boolean, text: string) => (
    <a
      href={href}
      aria-current={here ? 'page' : undefined}
      className={`rounded px-3 py-1 ${here ? 'bg-stone-200 font-medium dark:bg-stone-700' : 'hover:bg-stone-100 dark:hover:bg-stone-800'}`}
    >
      {text}
    </a>
  )

  return (
    <nav className="flex shrink-0 items-center gap-2 border-b border-stone-300 bg-white px-4 py-2 dark:border-stone-700 dark:bg-stone-900">
      <strong className="mr-4">Object detector</strong>
      {link('#/', !onJobs && !onModels, 'Projects')}
      {link('#/jobs', onJobs, activeJobs > 0 ? `Jobs (${activeJobs} active)` : 'Jobs')}
      {link('#/models', onModels, 'Models')}
      <ThemeToggle className="ml-auto" />
    </nav>
  )
}
