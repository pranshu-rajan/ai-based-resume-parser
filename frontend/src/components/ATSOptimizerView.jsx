import { useState } from "react"
import {
  aiOptimizeResumeATS,
  generateCoverLetter,
  parseResumeFile,
  parseSample,
  optimizeResumeATS,
  streamOptimizeResumeATS,
} from "../services/api"

export default function ATSOptimizerView({ job, samples }) {
  const [resume, setResume] = useState(null)
  const [report, setReport] = useState(null)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const [notes, setNotes] = useState("")
  const [draft, setDraft] = useState("")
  const [edits, setEdits] = useState([])
  const [aiSummary, setAiSummary] = useState("")
  const [aiSource, setAiSource] = useState("")
  const [coverTone, setCoverTone] = useState("concise")
  const [coverLetter, setCoverLetter] = useState("")
  const [coverSource, setCoverSource] = useState("")
  const [copied, setCopied] = useState(false)
  async function load(read) {
    setBusy("Reading document…")
    setError("")
    setResume(null)
    setReport(null)
    setNotes("")
    setDraft("")
    setEdits([])
    setAiSummary("")
    setAiSource("")
    setCoverLetter("")
    setCoverSource("")
    setCopied(false)
    try {
      const result = await read()
      setResume(result)
      setDraft(result.raw_text)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy("")
    }
  }
  async function review(stream = false) {
    setBusy("Checking required terms…")
    setError("")
    const input = { ...resume, raw_text: draft }
    try {
      if (stream) {
        setNotes("")
        await streamOptimizeResumeATS(input, job, (_, text) => setNotes(text))
      } else {
        const result = await optimizeResumeATS(input, job)
        setReport(result)
        setEdits(
          result.star_improvements.map((item) => ({
            ...item,
            text: item.improved_bullet,
            status: "pending",
          })),
        )
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy("")
    }
  }
  async function enhanceWithGroq() {
    setBusy("Enhancing resume with Groq…")
    setError("")
    const input = { ...resume, raw_text: draft }
    try {
      const result = await aiOptimizeResumeATS(input, job)
      setReport(result)
      setAiSummary(result.tailored_summary || "")
      setAiSource(
        result.source === "groq"
          ? `Groq (${result.model})`
          : "Local fallback (no Groq key)",
      )
      setEdits(
        (result.star_improvements || []).map((item) => ({
          ...item,
          text: item.improved_bullet,
          status: "pending",
        })),
      )
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy("")
    }
  }
  async function draftCoverLetter() {
    setBusy("Drafting cover letter with Groq…")
    setError("")
    setCopied(false)
    const input = { ...resume, raw_text: draft }
    try {
      const result = await generateCoverLetter(input, job, coverTone)
      setCoverLetter(result.cover_letter || "")
      setCoverSource(
        result.source === "groq"
          ? `Groq (${result.model})`
          : "Local fallback (no Groq key)",
      )
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy("")
    }
  }
  function update(i, changes) {
    setEdits((prev) =>
      prev.map((item, j) => (i === j ? { ...item, ...changes } : item)),
    )
  }
  function accept(item, i) {
    const lines = draft.split("\n")
    const line = lines.findIndex((text) => text.trim() === item.original_bullet)
    if (line < 0) return
    lines[line] = item.text
    setDraft(lines.join("\n"))
    update(i, { status: "accepted" })
    setNotes("")
    setReport(null)
  }
  function download() {
    const url = URL.createObjectURL(
      new Blob([draft], { type: "text/plain;charset=utf-8" }),
    )
    const link = document.createElement("a")
    link.href = url
    link.download = "reviewed-resume.txt"
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <>
      <section>
        <h2>Your document</h2>
        <div className="columns">
          <label>
            Upload resume
            <input
              disabled={!!busy}
              type="file"
              accept=".pdf,.docx,.txt"
              onChange={(e) => {
                const f = e.target.files[0]
                if (f) load(() => parseResumeFile(f))
                e.target.value = ""
              }}
            />
          </label>
          <label>
            Or try a fictional resume
            <select
              disabled={!!busy}
              value=""
              onChange={(e) => {
                const name = e.target.value
                if (name) load(() => parseSample(name))
              }}
            >
              <option value="">Select a sample</option>
              {samples.map((s) => (
                <option key={s.filename} value={s.filename}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {resume && (
          <>
            <p>
              {resume.file_name} ·{" "}
              {resume.extraction_method === "provider"
                ? "Groq extraction"
                : "Local extraction"}
            </p>
            <details>
              <summary>Read or edit extracted text</summary>
              <label>
                Resume draft
                <textarea
                  rows="10"
                  value={draft}
                  disabled={!!busy}
                  onChange={(e) => {
                    setDraft(e.target.value)
                    setReport(null)
                    setNotes("")
                    setEdits([])
                    setAiSummary("")
                    setAiSource("")
                    setCoverLetter("")
                    setCoverSource("")
                  }}
                />
              </label>
            </details>
            <div className="actions">
              <button
                className="primary"
                disabled={!!busy || !job || !draft.trim()}
                onClick={() => review()}
              >
                Review against role
              </button>
              <button
                disabled={!!busy || !job || !draft.trim()}
                onClick={enhanceWithGroq}
              >
                AI Enhance (Groq)
              </button>
              <button
                disabled={!!busy || !job || !draft.trim()}
                onClick={draftCoverLetter}
              >
                Draft cover letter (Groq)
              </button>
              <select
                aria-label="Cover letter tone"
                disabled={!!busy}
                value={coverTone}
                onChange={(e) => setCoverTone(e.target.value)}
              >
                <option value="concise">Concise tone</option>
                <option value="enthusiastic">Enthusiastic tone</option>
                <option value="executive">Executive tone</option>
              </select>
              <button
                disabled={!!busy || !job || !draft.trim()}
                onClick={() => review(true)}
              >
                Stream summary
              </button>
              <button onClick={download}>Download text draft</button>
            </div>
          </>
        )}
        <div role="status">{busy}</div>
        {error && <p role="alert">{error}</p>}
      </section>
      {report && (
        <section>
          <h2>Required terms</h2>
          <p>{report.overall_feedback}</p>
          <div className="columns">
            <div>
              <h3>Found in your draft</h3>
              <p>{report.found_keywords.join(", ") || "None found"}</p>
            </div>
            <div>
              <h3>Review against the role</h3>
              <p>
                {report.critical_missing_keywords.join(", ") ||
                  "None outstanding"}
              </p>
            </div>
          </div>
          {!edits.length && <p>No introductory phrases flagged for editing.</p>}
        </section>
      )}
      {aiSummary && (
        <section>
          <div className="bar">
            <h2>Tailored summary</h2>
            {aiSource && <small>{aiSource}</small>}
          </div>
          <p>{aiSummary}</p>
        </section>
      )}
      {coverLetter && (
        <section>
          <div className="bar">
            <h2>Tailored cover letter</h2>
            <div className="actions">
              {coverSource && <small>{coverSource}</small>}
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(coverLetter)
                  setCopied(true)
                }}
              >
                {copied ? "Copied" : "Copy letter"}
              </button>
            </div>
          </div>
          <pre>{coverLetter}</pre>
        </section>
      )}
      {!!edits.length && (
        <section>
          <h2>Review suggested edits</h2>
          {edits.map((item, i) => (
            <article key={i}>
              <blockquote>{item.original_bullet}</blockquote>
              {item.status === "pending" ? (
                <>
                  <label>
                    Suggested wording
                    <textarea
                      value={item.text}
                      onChange={(e) => update(i, { text: e.target.value })}
                    />
                  </label>
                  <p>{item.rationale}</p>
                  <div className="actions">
                    <button
                      disabled={!!busy || !item.text.trim()}
                      onClick={() => accept(item, i)}
                    >
                      Accept edit
                    </button>
                    <button
                      disabled={!!busy}
                      onClick={() => update(i, { status: "dismissed" })}
                    >
                      Dismiss
                    </button>
                  </div>
                </>
              ) : (
                <p>
                  {item.status === "accepted"
                    ? "Saved to your draft"
                    : "Dismissed"}
                </p>
              )}
            </article>
          ))}
        </section>
      )}
      {notes && (
        <section>
          <h2>Review summary</h2>
          <pre>{notes}</pre>
        </section>
      )}
    </>
  )
}
