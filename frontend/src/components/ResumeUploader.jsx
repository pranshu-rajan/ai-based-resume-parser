import { useState } from "react"
import { evaluateBatchFiles, evaluateBatchSamples } from "../services/api"
import CandidateLeaderboard from "./CandidateLeaderboard"

export default function ResumeUploader({ job, samples }) {
  const [files, setFiles] = useState([])
  const [mode, setMode] = useState("upload")
  const [rows, setRows] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [drag, setDrag] = useState(false)
  function reset(next, list) {
    setMode(next)
    setFiles(list)
    setRows([])
    setError("")
  }
  function add(list) {
    if (!busy && list.length) reset("upload", [...files, ...Array.from(list)])
  }
  const items = mode === "upload" ? files : samples
  async function run(retry) {
    const indices = items
      .map((_, i) => i)
      .filter((i) => !retry || rows[i]?.reason)
    setBusy(true)
    setError("")
    const next = retry ? [...rows] : []
    const inputs = indices.map((i) => items[i])
    try {
      const result =
        mode === "upload"
          ? await evaluateBatchFiles(inputs, job)
          : await evaluateBatchSamples(
              job,
              inputs.map((s) => s.filename),
            )
      applyResults(result.evaluations, result.failures)
    } catch (err) {
      if (err.failures?.length) applyResults([], err.failures)
      else setError(err.message)
    } finally {
      setBusy(false)
    }
    function applyResults(evals, failures) {
      const pending = [
        ...evals.map((value) => ({
          name: value.file_name,
          index: value.input_index,
          value,
        })),
        ...failures.map((f) => ({
          name: f.filename,
          index: f.index,
          reason: f.reason,
        })),
      ]
      for (const [position, i] of indices.entries()) {
        const name = items[i].filename ?? items[i].name
        const index = pending.findIndex((r) =>
          r.index != null ? Number(r.index) === position : r.name === name,
        )
        next[i] =
          index >= 0
            ? pending.splice(index, 1)[0]
            : { name, reason: "No result returned." }
      }
      setRows(next)
    }
  }
  return (
    <>
      <section>
        <div className="bar">
          <h2>Resumes</h2>
          <button
            disabled={busy || !samples.length}
            onClick={() => reset("sample", [])}
          >
            Try {samples.length} fictional samples
          </button>
        </div>
        <div
          className={"drop " + (drag ? "drag" : "")}
          onDragOver={(e) => {
            e.preventDefault()
            setDrag(true)
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDrag(false)
            add(e.dataTransfer.files)
          }}
        >
          <label>
            Choose resumes{" "}
            <input
              type="file"
              multiple
              accept=".pdf,.docx,.txt"
              disabled={busy}
              onChange={(e) => {
                add(e.target.files)
                e.target.value = ""
              }}
            />
          </label>
          <small>Or drop PDF, DOCX, or TXT files here · 15 MB per file · 10 files and 30 MB per batch</small>
        </div>
        {items.map((file, i) => (
          <div className="file" key={i}>
            <span>
              {file.filename ?? file.name}
              <small>
                {file.size_kb ?? Math.ceil(file.size / 1024)} KB ·{" "}
                {rows[i]?.reason ||
                  (rows[i]?.value ? "Reviewed" : busy ? "Processing" : "Ready")}
              </small>
            </span>
            {mode === "upload" && (
              <button
                disabled={busy}
                onClick={() =>
                  reset(
                    mode,
                    files.filter((_, idx) => idx !== i),
                  )
                }
              >
                Remove
              </button>
            )}
          </div>
        ))}
        <div className="actions">
          <button
            className="primary"
            disabled={busy || !job || !items.length}
            onClick={() => run(false)}
          >
            {busy ? "Reviewing…" : "Review resumes"}
          </button>
          {rows.some((r) => r.reason) && (
            <button disabled={busy} onClick={() => run(true)}>
              Retry failed files
            </button>
          )}
        </div>
        <p role="status">
          {busy
            ? "Reading documents…"
            : rows.length
              ? rows.filter((r) => r.value).length +
                " reviewed · " +
                rows.filter((r) => r.reason).length +
                " failed"
              : ""}
        </p>
        {error && <p role="alert">{error}</p>}
      </section>
      {rows.some((r) => r.value) && (
        <CandidateLeaderboard
          key={rows.map((r) => r.value?.candidate_id).join()}
          candidates={rows.flatMap((r) => (r.value ? [r.value] : []))}
          job={job}
        />
      )}
    </>
  )
}
