import { useState } from "react"
import Dialog from "./Dialog"
import { getCustomApiKey, setCustomApiKey } from "../services/api"
export default function ApiKeyModal({ onClose }) {
  const [key, setKey] = useState(getCustomApiKey)
  const [access, setAccess] = useState(() => sessionStorage.getItem("review_access_key") || "")
  return (
    <Dialog title="API settings" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          sessionStorage.setItem("review_access_key", access.trim())
          setCustomApiKey(key.trim())
          onClose()
        }}
      >
        <label>Workspace access key<input type="password" autoComplete="off" value={access} onChange={e => setAccess(e.target.value)} /></label>
        <label>
          Personal Groq key
          <input
            type="password"
            autoComplete="off"
            value={key}
            onChange={(e) => setKey(e.target.value)}
          />
        </label>
        <p>
          Your key stays in this tab for the session and is sent to the backend
          when you run a review. With a configured key, Groq processes resume
          text. Leave blank to use the server configuration.
        </p>
        <button className="primary">Save settings</button>
      </form>
    </Dialog>
  )
}
