/** A short message at the bottom of the screen. useToast() decides when it disappears. */
export default function Toast({ message }) {
  return message ? <div className="toast" role="status">{message}</div> : null
}
