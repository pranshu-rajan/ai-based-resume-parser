import { useEffect, useState } from "react"
import AgentPipelineDiagram from "./AgentPipelineDiagram"
import {
  evaluateWithAgents,
  fetchMCPCapabilities,
  optimizeATSWithAgents,
  parseResumeFile,
  parseSample,
  resumeAgentHITL,
  searchTalentPool,
  streamAgentEvaluation,
} from "../services/api"

export default function AgentWorkspace({ job, samples }) {
  const [selectedSample, setSelectedSample] = useState(samples?.[0]?.filename || "")
  const [uploadedFile, setUploadedFile] = useState(null)
  const [hitlEnabled, setHitlEnabled] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [traces, setTraces] = useState([])
  const [evaluation, setEvaluation] = useState(null)
  const [hitlThread, setHitlThread] = useState(null)
  const [reviewerNote, setReviewerNote] = useState("")
  const [overrideTier, setOverrideTier] = useState("")

  const [searchQuery, setSearchQuery] = useState("")
  const [searchResults, setSearchResults] = useState(null)
  const [mcpInfo, setMcpInfo] = useState(null)
  const [atsResult, setAtsResult] = useState(null)

  useEffect(() => {
    fetchMCPCapabilities().then(setMcpInfo).catch(() => {})
  }, [])

  async function resolveResume() {
    if (uploadedFile) return parseResumeFile(uploadedFile)
    const target = selectedSample || samples?.[0]?.filename
    if (!target) throw new Error("Select a sample resume or upload a file first.")
    return parseSample(target)
  }

  async function runStreamedGraph() {
    if (!job) return
    setBusy(true)
    setError("")
    setTraces([])
    setEvaluation(null)
    setHitlThread(null)

    try {
      const resume = await resolveResume()
      if (hitlEnabled) {
        const res = await evaluateWithAgents(resume, job, null, true)
        setTraces(res.traces || [])
        if (res.interrupted) {
          setHitlThread({ threadId: res.thread_id, payload: res.interrupt_payload })
        } else {
          setEvaluation(res.evaluation)
        }
      } else {
        await streamAgentEvaluation(
          resume,
          job,
          (event) => {
            if (event.traces) {
              setTraces((prev) => [...prev, ...event.traces])
            }
            if (event.evaluation) {
              setEvaluation(event.evaluation)
            }
          },
          false,
        )
      }
    } catch (err) {
      setError(err.message || "Agent execution failed.")
    } finally {
      setBusy(false)
    }
  }

  async function handleHitlDecision(approved) {
    if (!hitlThread) return
    setBusy(true)
    setError("")
    try {
      const res = await resumeAgentHITL(hitlThread.threadId, {
        approved,
        reviewer_note: reviewerNote,
        override_tier: overrideTier || null,
      })
      setTraces((prev) => [...prev, ...(res.traces || [])])
      setEvaluation(res.evaluation)
      setHitlThread(null)
    } catch (err) {
      setError(err.message || "Failed to resume HITL thread.")
    } finally {
      setBusy(false)
    }
  }

  async function runEthicalAtsGraph() {
    if (!job) return
    setBusy(true)
    setError("")
    setAtsResult(null)
    try {
      const resume = await resolveResume()
      const res = await optimizeATSWithAgents(resume, job)
      setAtsResult(res)
    } catch (err) {
      setError(err.message || "ATS multi-agent optimization failed.")
    } finally {
      setBusy(false)
    }
  }

  async function runTalentSearch(e) {
    e.preventDefault()
    if (!searchQuery.trim()) return
    setError("")
    try {
      const data = await searchTalentPool(searchQuery, job?.required_skills || [], 5)
      setSearchResults(data)
    } catch (err) {
      setError(err.message || "Talent search failed.")
    }
  }

  return (
    <>
      <section>
        <div className="bar">
          <h2>Multi-Agent Evaluation Studio (LangGraph + PydanticAI)</h2>
        </div>
        <div className="actions">
          <label>
            Sample resume{" "}
            <select
              value={selectedSample}
              disabled={busy || Boolean(uploadedFile)}
              onChange={(e) => setSelectedSample(e.target.value)}
            >
              {(samples || []).map((s) => (
                <option key={s.filename} value={s.filename}>
                  {s.filename}
                </option>
              ))}
            </select>
          </label>
          <label>
            Or upload{" "}
            <input
              type="file"
              accept=".pdf,.docx,.txt"
              disabled={busy}
              onChange={(e) => setUploadedFile(e.target.files?.[0] || null)}
            />
          </label>
          <label>
            <input
              type="checkbox"
              checked={hitlEnabled}
              disabled={busy}
              onChange={(e) => setHitlEnabled(e.target.checked)}
            />{" "}
            Enable HITL Review Pause (55–75% / Security Alerts)
          </label>
        </div>
        <div className="actions" style={{ marginTop: "0.75rem" }}>
          <button className="primary" disabled={busy || !job} onClick={runStreamedGraph}>
            {busy ? "Running Agents…" : hitlEnabled ? "Run Agent Graph (HITL)" : "Stream Agent Graph (SSE)"}
          </button>
          <button disabled={busy || !job} onClick={runEthicalAtsGraph}>
            Run Ethical ATS Verifier
          </button>
          {uploadedFile && (
            <button disabled={busy} onClick={() => setUploadedFile(null)}>
              Clear uploaded file
            </button>
          )}
        </div>
        {error && <p role="alert">{error}</p>}

        <AgentPipelineDiagram
          traces={traces}
          busy={busy}
          hitlPaused={Boolean(hitlThread)}
        />

        {traces.length > 0 && (
          <div style={{ marginTop: "1rem" }}>
            <h3>Agent Execution Trace</h3>
            {traces.map((t, idx) => (
              <div className="file" key={idx}>
                <span>
                  <strong>{t.node}</strong> · <small>{t.status}</small>
                  <div>
                    <small>{t.detail}</small>
                  </div>
                </span>
                <small>{t.duration_ms} ms</small>
              </div>
            ))}
          </div>
        )}

        {hitlThread && (
          <div style={{ marginTop: "1rem", padding: "1rem", border: "1px solid #b45309", borderRadius: "0.5rem" }}>
            <h3>Human-in-the-Loop Approval Required</h3>
            <p>
              <strong>{hitlThread.payload?.candidate_name}</strong> scored{" "}
              <strong>{hitlThread.payload?.overall_score}%</strong> ({hitlThread.payload?.match_tier}).{" "}
              {hitlThread.payload?.reason}
            </p>
            <div className="actions">
              <input
                type="text"
                placeholder="Reviewer note (optional)"
                value={reviewerNote}
                onChange={(e) => setReviewerNote(e.target.value)}
              />
              <select value={overrideTier} onChange={(e) => setOverrideTier(e.target.value)}>
                <option value="">Keep tier</option>
                <option value="Strong Fit">Strong Fit</option>
                <option value="Good Fit">Good Fit</option>
                <option value="Partial Fit">Partial Fit</option>
                <option value="Low Fit">Low Fit</option>
              </select>
              <button className="primary" disabled={busy} onClick={() => handleHitlDecision(true)}>
                Approve &amp; Resume
              </button>
              <button disabled={busy} onClick={() => handleHitlDecision(false)}>
                Reject
              </button>
            </div>
          </div>
        )}

        {evaluation && (
          <article style={{ marginTop: "1rem" }}>
            <h3>
              {evaluation.name} — {evaluation.overall_score}% ({evaluation.match_tier})
            </h3>
            <p>{evaluation.verdict}</p>

            {evaluation.score_breakdown && (
              <div className="score-grid">
                {[
                  ["Skills (35%)", evaluation.score_breakdown.skills_score],
                  ["Experience (25%)", evaluation.score_breakdown.experience_score],
                  ["Impact / STAR (20%)", evaluation.score_breakdown.impact_score],
                  ["Education (10%)", evaluation.score_breakdown.education_score],
                  ["Trajectory (10%)", evaluation.score_breakdown.trajectory_score],
                  ["Hybrid Similarity", evaluation.score_breakdown.semantic_similarity],
                ].map(([label, val]) => (
                  <div className="score-card" key={label}>
                    <div className="pipeline-head">
                      <small>{label}</small>
                      <strong>{Math.round(val ?? 0)}%</strong>
                    </div>
                    <div className="score-bar">
                      <div className="score-fill" style={{ width: `${Math.min(100, Math.max(0, val || 0))}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            )}

            <p>
              <small>
                Verified skills: {(evaluation.matching_skills || []).join(", ") || "None"} · Missing:{" "}
                {(evaluation.missing_skills || []).join(", ") || "None"}
              </small>
            </p>

            {evaluation.evidence && Object.keys(evaluation.evidence).length > 0 && (
              <details style={{ marginTop: "0.5rem" }}>
                <summary>Grounded Evidence Passages ({Object.keys(evaluation.evidence).length})</summary>
                {Object.entries(evaluation.evidence).map(([skill, passage]) => (
                  <blockquote key={skill}>
                    <strong>{skill}:</strong> {passage}
                  </blockquote>
                ))}
              </details>
            )}

            {evaluation.red_flags?.length > 0 && (
              <div style={{ marginTop: "0.5rem" }}>
                <strong>Red Flags &amp; Gaps</strong>
                <ul>
                  {evaluation.red_flags.map((rf, i) => (
                    <li key={i}>{rf}</li>
                  ))}
                </ul>
              </div>
            )}

            {evaluation.recommended_interview_questions?.length > 0 && (
              <details style={{ marginTop: "0.5rem" }}>
                <summary>Recommended Interview Questions ({evaluation.recommended_interview_questions.length})</summary>
                <ul>
                  {evaluation.recommended_interview_questions.map((q, i) => (
                    <li key={i}>{q}</li>
                  ))}
                </ul>
              </details>
            )}
          </article>
        )}

        {atsResult?.report && (
          <article style={{ marginTop: "1rem" }}>
            <h3>
              Ethical ATS Report — {atsResult.report.keyword_match_percentage ?? 0}% Keyword Match
            </h3>
            <p>{atsResult.report.tailored_summary || atsResult.report.overall_feedback}</p>
            <p>
              <small>
                Verified STAR rewrites: {atsResult.report.star_improvements?.length || 0} ·
                Rejected ungrounded: {atsResult.report.rejected_ungrounded_count || 0}
              </small>
            </p>
            {atsResult.report.star_improvements?.map((item, idx) => (
              <blockquote key={idx}>
                <div><small>Original:</small> {item.original_bullet}</div>
                <div><small>Verified Improvement:</small> <strong>{item.improved_bullet}</strong></div>
                <div><small>{item.rationale}</small></div>
              </blockquote>
            ))}
          </article>
        )}
      </section>

      <section>
        <h2>Hybrid Vector Talent Search (RRF)</h2>
        <form className="actions" onSubmit={runTalentSearch}>
          <input
            type="text"
            placeholder="Search evaluated talent (e.g., Python FastAPI Docker)"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            style={{ flex: 1, minWidth: "14rem" }}
          />
          <button className="primary" type="submit">
            Search Talent Pool
          </button>
        </form>
        {searchResults && (
          <div style={{ marginTop: "0.75rem" }}>
            <small>Indexed candidates: {searchResults.indexed_candidates}</small>
            {(searchResults.results || []).map((r) => (
              <div className="file" key={r.candidate_id}>
                <span>
                  <strong>{r.name}</strong> · <small>RRF: {r.rrf_score} | Dense: {r.dense_similarity}% | Lexical: {r.lexical_score}%</small>
                  <div>
                    <small>{r.snippet}</small>
                  </div>
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      {mcpInfo && (
        <section>
          <h2>MCP Server Capabilities ({mcpInfo.server})</h2>
          <p>
            <small>
              Tools ({mcpInfo.tools?.length || 0}): {(mcpInfo.tools || []).map((t) => t.name).join(", ")}
            </small>
          </p>
          <p>
            <small>
              Resources ({mcpInfo.resources?.length || 0}): {(mcpInfo.resources || []).map((r) => r.uri).join(", ")}
            </small>
          </p>
          <p>
            <small>
              Prompts ({mcpInfo.prompts?.length || 0}): {(mcpInfo.prompts || []).map((p) => p.name).join(", ")}
            </small>
          </p>
        </section>
      )}
    </>
  )
}
