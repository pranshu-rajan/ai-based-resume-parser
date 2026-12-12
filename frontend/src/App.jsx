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
        <details className="how-it-works">
          <summary>
            <strong>How TalentIntel evaluates resumes</strong> — 6-stage grounded multi-agent pipeline
          </summary>
          <p>
            <small>
              1. <strong>Document &amp; Guardrail:</strong> Extracts text from PDF/DOCX/TXT and blocks prompt-injection overrides.{" "}
              2. <strong>MCP Evidence &amp; Vector Index:</strong> Locates exact verbatim passages (preserving C++, C#, .NET, CI/CD) and indexes into the Hybrid RRF store.{" "}
              3. <strong>Parallel Specialists:</strong> Technical Assessor (35%) and Impact/Tenure Assessor (25% Exp, 20% Impact, 10% Edu, 10% Trajectory) score independently.{" "}
              4. <strong>Adversarial Skeptic &amp; Judge:</strong> Challenges score gaps, loops for re-verification if needed, and supports Human-in-the-Loop approval in <strong>Agent Studio</strong>.
            </small>
          </p>
        </details>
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
