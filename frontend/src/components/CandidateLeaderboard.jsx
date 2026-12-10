import { useState } from "react"
import Dialog from "./Dialog"
import { compareCandidatesAI, generateInterviewQuestions } from "../services/api"

function exportRows(candidates) {
  const field = (value) =>
    '"' +
    String(value)
      .replace(/^[=+@\-\t\r]/, (s) => "'" + s)
      .replaceAll('"', '""') +
    '"'
  const lines = [
    ["Name", "File", "Matched required terms", "Unmatched required terms"],
    ...candidates.map((c) => [
      c.name,
      c.file_name,
      c.matching_skills.join(", "),
      c.missing_skills.join(", "),
    ]),
  ]
  const url = URL.createObjectURL(
    new Blob([lines.map((row) => row.map(field).join(",")).join("\r\n")], {
      type: "text/csv;charset=utf-8",
    }),
  )
  const a = document.createElement("a")
  a.href = url
  a.download = "resume-review.csv"
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export default function CandidateLeaderboard({ candidates, job }) {
  const [sort, setSort] = useState("coverage")
  const [selection, select] = useState([])
  const [opened, open] = useState([])
  const [questionsData, setQuestionsData] = useState(null)
  const [questionsBusy, setQuestionsBusy] = useState(false)
  const [questionsError, setQuestionsError] = useState("")
  const [compareData, setCompareData] = useState(null)
  const [compareBusy, setCompareBusy] = useState(false)
  const [compareError, setCompareError] = useState("")

  function openCandidates(list) {
    setQuestionsData(null)
    setQuestionsError("")
    setCompareData(null)
    setCompareError("")
    open(list)
  }

  async function handleCompareAI(a, b) {
    if (!a?.parsed_resume || !b?.parsed_resume) return
    setCompareBusy(true)
    setCompareError("")
    try {
      const result = await compareCandidatesAI(a.parsed_resume, b.parsed_resume, job)
      setCompareData(result)
    } catch (err) {
      setCompareError(err.message || "Could not synthesize comparison.")
    } finally {
      setCompareBusy(false)
    }
  }

  async function handleGenerateQuestions(candidate) {
    if (!candidate?.parsed_resume) return
    setQuestionsBusy(true)
    setQuestionsError("")
    try {
      const result = await generateInterviewQuestions(
        candidate.parsed_resume,
        job,
        candidate.missing_skills || [],
      )
      setQuestionsData(result)
    } catch (err) {
      setQuestionsError(err.message || "Could not generate interview questions.")
    } finally {
      setQuestionsBusy(false)
    }
  }
  const ordered = [...candidates].sort(
    (a, b) =>
      (sort === "coverage"
        ? b.matching_skills.length - a.matching_skills.length
        : 0) || a.name.localeCompare(b.name),
  )
  return (
    <section>
      <h2>Results for {job.title}</h2>
      <div className="bar">
        <label>
          Sort by{" "}
          <select value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="coverage">Required terms found</option>
            <option value="name">Candidate name</option>
          </select>
        </label>
        <div className="actions">
          <button onClick={() => exportRows(ordered)}>Export CSV</button>
          <button
            disabled={selection.length !== 2}
            onClick={() => openCandidates(selection)}
          >
            Compare selected
          </button>
        </div>
      </div>
      {ordered.map((c) => (
        <div className="file" key={c.candidate_id}>
          <label className="check">
            <input
              type="checkbox"
              checked={selection.includes(c)}
              disabled={selection.length === 2 && !selection.includes(c)}
              onChange={() =>
                select(
                  selection.includes(c)
                    ? selection.filter((x) => x !== c)
                    : [...selection, c],
                )
              }
            />
            {c.name}
            <small>{c.file_name}</small>
          </label>
          <span>
            {job.required_skills.length
              ? c.matching_skills.length +
                " / " +
                (c.matching_skills.length + c.missing_skills.length) +
                " terms"
              : "No required terms"}
          </span>
          <button onClick={() => openCandidates([c])}>View evidence</button>
        </div>
      ))}
      {opened.length > 0 && (
        <Dialog
          title={opened.length === 2 ? "Compare evidence" : opened[0].name}
          onClose={() => openCandidates([])}
        >
          <p>{job.title}</p>
          {opened.map((c) => (
            <small key={c.candidate_id}>
              {c.file_name} ·{" "}
              {c.parsed_resume?.extraction_method === "provider"
                ? "Groq extraction"
                : "Local extraction"}
            </small>
          ))}
          {!job.required_skills.length && <p>No required terms supplied.</p>}
          {Array.from(new Set(job.required_skills)).map((term) => (
            <div className="criterion" key={term}>
              <h3>{term}</h3>
              <div className="columns">
                {opened.map((c) => (
                  <div key={c.candidate_id}>
                    <strong>{c.name}</strong>
                    <blockquote>
                      {c.evidence?.[term] || "No exact mention found."}
                    </blockquote>
                  </div>
                ))}
              </div>
            </div>
          ))}
          {opened.map((c) => (
            <details key={c.candidate_id}>
              <summary>Extracted text · {c.file_name}</summary>
              <pre>{c.parsed_resume?.raw_text}</pre>
            </details>
          ))}
          {opened.length === 1 && opened[0].parsed_resume && (
            <div className="criterion">
              <div className="bar">
                <h3>Tailored interview questions</h3>
                <button
                  type="button"
                  disabled={questionsBusy}
                  onClick={() => handleGenerateQuestions(opened[0])}
                >
                  {questionsBusy ? "Generating…" : "Generate with Groq"}
                </button>
              </div>
              {questionsError && <p role="alert">{questionsError}</p>}
              {questionsData?.questions?.length > 0 && (
                <div>
                  <small>
                    Source: {questionsData.source === "groq" ? `Groq (${questionsData.model})` : "Heuristic fallback"}
                  </small>
                  {questionsData.questions.map((q, idx) => (
                    <article key={idx}>
                      <strong>{q.focus_area}</strong>
                      <p>{q.question}</p>
                      <small>Look for: {q.what_to_look_for}</small>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}
          {opened.length === 2 && opened[0].parsed_resume && opened[1].parsed_resume && (
            <div className="criterion">
              <div className="bar">
                <h3>Hiring panel synthesis</h3>
                <button
                  type="button"
                  disabled={compareBusy}
                  onClick={() => handleCompareAI(opened[0], opened[1])}
                >
                  {compareBusy ? "Synthesizing…" : "Compare with Groq"}
                </button>
              </div>
              {compareError && <p role="alert">{compareError}</p>}
              {compareData && (
                <div>
                  <small>
                    Source: {compareData.source === "groq" ? `Groq (${compareData.model})` : "Heuristic fallback"}
                  </small>
                  <p><strong>Recommendation:</strong> {compareData.winner_recommendation}</p>
                  {compareData.tradeoffs?.length > 0 && (
                    <ul>
                      {compareData.tradeoffs.map((t, idx) => (
                        <li key={idx}>{t}</li>
                      ))}
                    </ul>
                  )}
                  {compareData.hiring_panel_notes && (
                    <p><small>Panel note: {compareData.hiring_panel_notes}</small></p>
                  )}
                </div>
              )}
            </div>
          )}
        </Dialog>
      )}
    </section>
  )
}
