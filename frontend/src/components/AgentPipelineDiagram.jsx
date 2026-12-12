const PIPELINE_STAGES = [
  {
    id: "guardrail",
    step: "1",
    title: "Security Guardrail",
    role: "Prompt-Injection & Safety",
    summary: "Scans untrusted resume text for hidden override commands before scoring.",
  },
  {
    id: "evidence_enrichment",
    step: "2",
    title: "Evidence & Vector Index",
    role: "MCP Tools + Hybrid RRF",
    summary: "Extracts verbatim skill passages and indexes candidate chunks into the vector store.",
  },
  {
    id: "technical_assessor",
    step: "3a",
    title: "Technical Assessor",
    role: "Parallel Specialist",
    summary: "Scores hard skills & architecture depth using only verified resume spans.",
  },
  {
    id: "impact_assessor",
    step: "3b",
    title: "Impact & Tenure Assessor",
    role: "Parallel Specialist",
    summary: "Evaluates years of experience, degree fit, quantified metrics, and growth.",
  },
  {
    id: "skeptic_critic",
    step: "4",
    title: "Adversarial Skeptic",
    role: "Cyclic Critic",
    summary: "Challenges score gaps, flags missing skills, and triggers a re-check if variance ≥ 45 pts.",
  },
  {
    id: "calibration_judge",
    step: "5",
    title: "Calibration Judge",
    role: "Weighted Rubric",
    summary: "Combines 5 pillars (35/25/10/20/10%) and pauses for HITL review if borderline or flagged.",
  },
]

export default function AgentPipelineDiagram({ traces = [], busy = false, hitlPaused = false }) {
  const byNode = new Map()
  for (const t of traces) {
    byNode.set(t.node, t)
  }

  return (
    <div style={{ marginTop: "1rem" }}>
      <div className="bar">
        <h3>How the Multi-Agent Evaluator Works</h3>
        <small>
          {hitlPaused
            ? "Paused at Calibration Judge for Human-in-the-Loop approval"
            : busy
              ? "Executing LangGraph nodes…"
              : traces.length
                ? `Completed ${traces.length} node step(s)`
                : "Ready — run an evaluation to watch each agent execute"}
        </small>
      </div>
      <div className="pipeline-grid">
        {PIPELINE_STAGES.map((stage) => {
          const trace = byNode.get(stage.id)
          const status = hitlPaused && stage.id === "calibration_judge"
            ? "interrupted"
            : trace?.status || (busy ? "active" : "idle")
          return (
            <div key={stage.id} className={`pipeline-step is-${status}`}>
              <div className="pipeline-head">
                <span className="pipeline-badge">Step {stage.step}</span>
                {trace ? (
                  <small>{trace.duration_ms} ms · {trace.status}</small>
                ) : (
                  <small>{stage.role}</small>
                )}
              </div>
              <strong>{stage.title}</strong>
              <small>{trace?.detail || stage.summary}</small>
            </div>
          )
        })}
      </div>
    </div>
  )
}
