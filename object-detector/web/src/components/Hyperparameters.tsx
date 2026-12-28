import { FIXED, HYPERPARAMETERS, bestTrial, type Settings, type Trial } from '../hyperparameters.ts'

const muted = 'text-stone-500 dark:text-stone-400'
const cell = 'px-2 py-1 text-left align-top'

// What each setting does, with the value a run used if there is one.
export function Explained({ used }: { used?: Settings }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className={muted}>
          <tr>
            <th className={cell}>Setting</th>
            {used && <th className={cell}>Used</th>}
            <th className={cell}>Default</th>
            <th className={cell}>Range</th>
            <th className={cell}>What it does</th>
          </tr>
        </thead>
        <tbody>
          {HYPERPARAMETERS.map((h) => (
            <tr key={h.key} className="border-t border-stone-300 dark:border-stone-700">
              <th className={`${cell} font-medium`}>{h.name}</th>
              {used && <td className={`${cell} font-medium`}>{used[h.key]}</td>}
              <td className={cell}>{h.normal}</td>
              <td className={cell}>{h.range}</td>
              <td className={cell}>{h.about}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// What every run does that nobody here can change.
export function Fixed() {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className={muted}>
          <tr>
            <th className={cell}>Fixed setting</th>
            <th className={cell}>Value</th>
            <th className={cell}>What it does</th>
          </tr>
        </thead>
        <tbody>
          {FIXED.map((f) => (
            <tr key={f.name} className="border-t border-stone-300 dark:border-stone-700">
              <th className={`${cell} font-medium`}>{f.name}</th>
              <td className={cell}>{f.value}</td>
              <td className={cell}>{f.about}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// A tuning run's trials side by side, the best one marked.
export function Trials({ trials }: { trials: Trial[] }) {
  const best = bestTrial(trials)
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className={muted}>
          <tr>
            <th className={cell}>Trial</th>
            <th className={cell}>Score</th>
            <th className={cell}>Minutes</th>
            {HYPERPARAMETERS.map((h) => (
              <th key={h.key} className={cell}>
                {h.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {trials.map((trial, i) => (
            <tr
              key={i}
              className={`border-t border-stone-300 dark:border-stone-700 ${i === best ? 'bg-green-100 dark:bg-green-950' : ''}`}
            >
              <th className={cell}>
                {i + 1}
                {i === best && ' (best)'}
              </th>
              <td className={cell}>
                {trial.score != null ? trial.score.toFixed(3) : (trial.error ?? 'no score')}
              </td>
              <td className={cell}>{(trial.seconds / 60).toFixed(1)}</td>
              {HYPERPARAMETERS.map((h) => (
                <td key={h.key} className={cell}>
                  {trial.settings?.[h.key] ?? '–'}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
