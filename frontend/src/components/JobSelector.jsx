import { useState } from "react"
import { parseJobDescription } from "../services/api"

export default function JobSelector({
  templates,
  selectedJob,
  setSelectedJob,
}) {
  const [custom, showCustom] = useState(false)
  const [draft, setDraft] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function parse(event) {
    event.preventDefault()
    setBusy(true)
    setError("")
    try {
      setSelectedJob(await parseJobDescription(draft))
      showCustom(false)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <section>
      <div className="bar">
        <h2>Target role</h2>
        <button disabled={busy} onClick={() => showCustom(!custom)}>
          {custom ? "Close editor" : "Paste a job description"}
        </button>
      </div>
      <label>
        Role{" "}
        <select
          disabled={busy}
          value={selectedJob?.id ?? ""}
          onChange={(e) =>
            setSelectedJob(templates.find((job) => job.id === e.target.value))
          }
        >
          {!selectedJob && <option value="">Choose a role</option>}
          {selectedJob && !templates.some((j) => j.id === selectedJob.id) && (
            <option value={selectedJob.id}>{selectedJob.title}</option>
          )}
          {templates.map((job) => (
            <option value={job.id} key={job.id}>
              {job.title} · {job.company} (sample)
            </option>
          ))}
        </select>
      </label>
      {custom && (
        <form onSubmit={parse}>
          <label>
            Job description
            <textarea
              value={draft}
              required
              onChange={(e) => setDraft(e.target.value)}
              placeholder={"Role title\nRequired skills: SQL, Python"}
            />
          </label>
          <button disabled={busy || !draft.trim()}>
            {busy ? "Reading…" : "Use this role"}
          </button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
      {selectedJob && (
        <details>
          <summary>
            Role requirements ({selectedJob.required_skills.length})
          </summary>
          <p>
            {selectedJob.required_skills.join(" · ") ||
              "No required terms identified."}
          </p>
          {selectedJob.preferred_skills.length > 0 && (
            <p>Preferred · {selectedJob.preferred_skills.join(", ")}</p>
          )}
          {selectedJob.minimum_experience != null && (
            <p>Minimum experience · {selectedJob.minimum_experience} years</p>
          )}
          {selectedJob.responsibilities.map((item, i) => (
            <p key={i}>{item}</p>
          ))}
        </details>
      )}
    </section>
  )
}
