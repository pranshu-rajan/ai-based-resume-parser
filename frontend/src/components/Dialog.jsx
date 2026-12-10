import { useEffect, useRef } from "react"
export default function Dialog({ title, onClose, children }) {
  const ref = useRef(null)
  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog ref={ref} aria-label={title} onCancel={onClose}>
      <div className="bar">
        <h2>{title}</h2>
        <button onClick={onClose}>Close</button>
      </div>
      {children}
    </dialog>
  )
}
