import { ApiError } from "../api/client";

export function Loading({ label }: { label: string }) {
  return (
    <div className="loading" role="status">
      <span className="loading-bar" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function Failure({ error, retry }: { error: unknown; retry?: () => void }) {
  const message =
    error instanceof ApiError
      ? error.code === "database_not_configured"
        ? "The API has no database. Start it with FIELDWISE_DATABASE_URL set."
        : error.message
      : "Something went wrong.";
  return (
    <div className="failure" role="alert">
      <p>{message}</p>
      {retry && (
        <button type="button" className="button" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}
