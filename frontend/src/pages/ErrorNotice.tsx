import { spotifyLoginUrl, youtubeLoginUrl } from '../api'

interface ErrorNoticeProps {
  message: string
  onRetry?: () => void
}

// An error with what can be done about it: retry, or reconnect the account
// when that is what the backend asked for.
export default function ErrorNotice({ message, onRetry }: ErrorNoticeProps) {
  const reconnect = /Reconectá|No autenticado/.test(message)
  const youtube = message.includes('YouTube')
  return (
    <p className="error" role="alert">
      {message}{' '}
      {onRetry && (
        <button className="link-button" onClick={onRetry}>
          Reintentar
        </button>
      )}
      {reconnect && youtube && (
        <a href={youtubeLoginUrl()} className="link-button">
          Reconectar YouTube
        </a>
      )}
      {reconnect && !youtube && (
        <a href={spotifyLoginUrl()} className="link-button">
          Reconectar Spotify
        </a>
      )}
    </p>
  )
}
