import { useEffect, useState } from "react"
import Dialog from "./Dialog"
import {
  fetchGroqModels,
  getCustomApiKey,
  getGroqModel,
  setCustomApiKey,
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
  const [key, setKey] = useState(getCustomApiKey)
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
    setStatus("Verifying Groq API key…")
    try {
      sessionStorage.setItem("review_access_key", access.trim())
      const result = await verifyGroqKey(key.trim())
      setStatus(result.detail || (result.valid ? "Groq API key verified." : "Invalid Groq API key."))
    } catch (err) {
      setStatus(err.message || "Could not verify Groq API key.")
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
          setCustomApiKey(key.trim())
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
        <label htmlFor="personal-groq-key">
          Personal Groq key
          <input
            id="personal-groq-key"
            name="personal_groq_key"
            type="password"
            autoComplete="off"
            value={key}
            onChange={(e) => setKey(e.target.value)}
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
          Your key and model choice stay in this tab for the session and are
          sent to the backend when you run a review. Leave blank to use the
          server configuration.
        </p>
        {status && <p role="status">{status}</p>}
        <div className="actions">
          <button type="button" disabled={testing} onClick={handleVerify}>
            {testing ? "Testing…" : "Test Groq key"}
          </button>
          <button className="primary">Save settings</button>
        </div>
      </form>
    </Dialog>
  )
}
