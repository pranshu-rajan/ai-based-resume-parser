import { useEffect, useState } from "react"
import Dialog from "./Dialog"
import {
  fetchGroqModels,
  getGroqModel,
  setGroqModel,
  verifyGroqKey,
} from "../services/api"

const FALLBACK_MODELS = [
  { id: "openai/gpt-oss-120b", label: "GPT-OSS 120B (Primary)" },
  { id: "llama-3.3-70b-versatile", label: "Llama 3.3 70B Versatile" },
  { id: "llama-3.1-8b-instant", label: "Llama 3.1 8B Instant" },
  { id: "qwen/qwen3-32b", label: "Qwen 3 32B" },
]

export default function ApiKeyModal({ onClose }) {
  const [model, setModel] = useState(getGroqModel)
  const [models, setModels] = useState(FALLBACK_MODELS)
  const [access, setAccess] = useState(() => sessionStorage.getItem("review_access_key") || "")
  const [status, setStatus] = useState("")
  const [testing, setTesting] = useState(false)

  useEffect(() => {
    fetchGroqModels()
      .then((data) => {
        if (Array.isArray(data?.models) && data.models.length) {
          setModels(data.models)
        }
      })
      .catch(() => {})
  }, [])

  async function handleVerify() {
    setTesting(true)
    setStatus("Testing server Groq connection…")
    try {
      sessionStorage.setItem("review_access_key", access.trim())
      const result = await verifyGroqKey()
      setStatus(result.detail || (result.valid ? "Server Groq connection verified." : "Server Groq key is not configured or invalid."))
    } catch (err) {
      setStatus(err.message || "Could not verify server Groq connection.")
    } finally {
      setTesting(false)
    }
  }

  return (
    <Dialog title="API settings" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          sessionStorage.setItem("review_access_key", access.trim())
          setGroqModel(model)
          onClose()
        }}
      >
        <label htmlFor="workspace-access-key">
          Workspace access key
          <input
            id="workspace-access-key"
            name="workspace_access_key"
            type="password"
            autoComplete="off"
            value={access}
            onChange={(e) => setAccess(e.target.value)}
          />
        </label>
        <label htmlFor="groq-model-select">
          Groq model
          <select
            id="groq-model-select"
            name="groq_model"
            value={model}
            onChange={(e) => setModel(e.target.value)}
          >
            <option value="">Server default</option>
            {models.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label || item.id}
              </option>
            ))}
          </select>
        </label>
        <p>
          All AI features use the server&apos;s configured Groq API key — no
          personal Groq key is required. Choose a Groq model for this session or
          enter the workspace access key if prompted.
        </p>
        {status && <p role="status">{status}</p>}
        <div className="actions">
          <button type="button" disabled={testing} onClick={handleVerify}>
            {testing ? "Testing…" : "Test Groq connection"}
          </button>
          <button className="primary">Save settings</button>
        </div>
      </form>
    </Dialog>
  )
}
