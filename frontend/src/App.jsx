import { lazy, Suspense, useEffect, useState } from "react"
import JobSelector from "./components/JobSelector"
import ResumeUploader from "./components/ResumeUploader"

import ApiKeyModal from "./components/ApiKeyModal"
import { fetchJobTemplates, fetchSampleResumes } from "./services/api"

const ATSOptimizerView = lazy(() => import("./components/ATSOptimizerView"))
const AgentWorkspace = lazy(() => import("./components/AgentWorkspace"))

function useCatalogue(fetchItems) {
  const [items, setItems] = useState([])
  const [error, setError] = useState("")
  const [attempt, retry] = useState(0)
  useEffect(() => {
    let active = true
    setError("")
    fetchItems()
      .then((data) => {
        if (active) setItems(data)
      })
      .catch((err) => {
        if (active) setError(err.message)
      })
    return () => {
      active = false
    }
  }, [attempt, fetchItems])
  return { items, error, retry: () => retry((n) => n + 1) }
}

export default function App() {
  const roles = useCatalogue(fetchJobTemplates)
  const samples = useCatalogue(fetchSampleResumes)
  const [chosen, setChosen] = useState(null)
  const job = chosen ?? roles.items[0]
  const [mode, setMode] = useState("recruiter")
  const [settings, showSettings] = useState(false)
  return (
    <>
      <header>
        <a className="brand" href="./">
          TalentIntel<span> / Resume review</span>
        </a>
        <nav aria-label="Workspace">
          {[
            ["recruiter", "Hiring review"],
            ["candidate", "My resume"],
            ["agents", "Agent Studio"],
          ].map(([id, label]) => (
            <button
              key={id}
              aria-pressed={id === mode}
              onClick={() => setMode(id)}
            >
              {label}
            </button>
          ))}
        </nav>
        <button onClick={() => showSettings(true)}>API settings</button>
      </header>
      <main>
        <h1>
          {mode === "recruiter"
            ? "Review candidates"
            : mode === "candidate"
              ? "Review your resume"
              : "Multi-Agent Studio"}
        </h1>
        {[roles, samples].map(
          (source, i) =>
            source.error && (
              <p role="alert" key={i}>
                {source.error} <button onClick={source.retry}>Retry</button>
              </p>
            ),
        )}
        <JobSelector
          templates={roles.items}
          selectedJob={job}
          setSelectedJob={setChosen}
        />
        {mode === "recruiter" ? (
          <ResumeUploader
            key={JSON.stringify(job)}
            job={job}
            samples={samples.items}
          />
        ) : mode === "candidate" ? (
          <Suspense fallback={<p role="status">Loading resume editor…</p>}>
            <ATSOptimizerView
              key={JSON.stringify(job)}
              job={job}
              samples={samples.items}
            />
          </Suspense>
        ) : (
          <Suspense fallback={<p role="status">Loading Agent Studio…</p>}>
            <AgentWorkspace
              key={JSON.stringify(job)}
              job={job}
              samples={samples.items}
            />
          </Suspense>
        )}
      </main>
      {settings && <ApiKeyModal onClose={() => showSettings(false)} />}
    </>
  )
}
