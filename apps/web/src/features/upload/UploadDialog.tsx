import { useEffect, useId, useMemo, useState, type DragEvent } from "react";
import { useNavigate } from "react-router";
import { ApiError, setAdminToken } from "../../api/client";
import { useDocumentTypes, useUpload } from "../../api/hooks";
import { useUi } from "../../app/ui";
import { Dialog } from "../../components/Dialog";
import { checkUpload, MAX_UPLOAD_BYTES, megabytes } from "../../lib/upload";

function UploadForm({ close }: { close: () => void }) {
  const navigate = useNavigate();
  const { announce } = useUi();
  const types = useDocumentTypes();
  const upload = useUpload();
  const [file, setFile] = useState<File | null>(null);
  const [documentType, setDocumentType] = useState("receipt");
  const [dragging, setDragging] = useState(false);
  const [token, setToken] = useState("");
  const inputId = useId();
  const problem = file ? checkUpload(file) : null;

  const preview = useMemo(
    () => (file && !problem ? URL.createObjectURL(file) : null),
    [file, problem],
  );
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );

  function choose(files: FileList | null) {
    const next = files?.[0];
    if (next) {
      setFile(next);
      upload.reset();
    }
  }

  function onDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    choose(event.dataTransfer.files);
  }

  const needsToken = upload.error instanceof ApiError && upload.error.status === 401;
  const serverError =
    upload.error instanceof ApiError
      ? upload.error.message
      : upload.error
        ? "Upload failed."
        : null;

  return (
    <form
      className="upload"
      onSubmit={(event) => {
        event.preventDefault();
        if (!file || problem) return;
        if (token) setAdminToken(token);
        upload.mutate(
          { file, documentType },
          {
            onSuccess: (result) => {
              announce(
                result.duplicate
                  ? "This page was uploaded before. Opening it."
                  : "Uploaded. Reading the page.",
              );
              close();
              void navigate(`/documents/${result.id}`);
            },
          },
        );
      }}
    >
      <header className="upload-head">
        <h2>Upload a page</h2>
        <p className="muted">
          It is read twice by the model, checked against OCR and arithmetic, and every field gets a
          calibrated confidence. Only the doubtful ones come back to you.
        </p>
      </header>

      <fieldset className="upload-types">
        <legend>Document type</legend>
        <div className="segmented">
          {(types.data ?? []).map((t) => (
            <label key={t.name} className={t.available ? "" : "is-disabled"}>
              <input
                type="radio"
                name="document_type"
                value={t.name}
                checked={documentType === t.name}
                disabled={!t.available}
                onChange={() => {
                  setDocumentType(t.name);
                }}
              />
              <span>{t.label}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <label
        htmlFor={inputId}
        className={`dropzone${dragging ? " is-dragging" : ""}${preview ? " has-file" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => {
          setDragging(false);
        }}
        onDrop={onDrop}
      >
        {preview ? (
          <img src={preview} alt="" className="dropzone-preview" />
        ) : (
          <svg viewBox="0 0 48 48" aria-hidden="true" className="dropzone-icon">
            <rect x="11" y="6" width="26" height="36" rx="3" />
            <path d="M17 16h14M17 22h14M17 28h8" />
            <path d="M24 46V34M19 39l5-5 5 5" className="dropzone-arrow" />
          </svg>
        )}
        <span className="dropzone-text">
          {file ? (
            <>
              <strong>{file.name}</strong>
              <span className="muted">{megabytes(file.size)} · choose another</span>
            </>
          ) : (
            <>
              <strong>Drop a page here, or choose a file</strong>
              <span className="muted">JPEG, PNG or WebP, up to {megabytes(MAX_UPLOAD_BYTES)}</span>
            </>
          )}
        </span>
        <input
          id={inputId}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          className="visually-hidden"
          onChange={(event) => {
            choose(event.currentTarget.files);
          }}
        />
      </label>

      {needsToken && (
        <label className="upload-token">
          <span>Admin token</span>
          <input
            type="password"
            autoComplete="off"
            value={token}
            onChange={(event) => {
              setToken(event.currentTarget.value);
            }}
          />
          <span className="muted">This deployment needs its admin token to accept uploads.</span>
        </label>
      )}

      {(problem ?? serverError) && (
        <p className="upload-error" role="alert">
          {problem ?? serverError}
        </p>
      )}

      <footer className="upload-actions">
        <button type="button" className="button" onClick={close}>
          Cancel
        </button>
        <button
          type="submit"
          className="button button-primary"
          disabled={!file || Boolean(problem) || upload.isPending}
        >
          {upload.isPending ? "Uploading…" : "Upload and read"}
        </button>
      </footer>
    </form>
  );
}

export function UploadDialog() {
  const { uploadOpen, setUploadOpen } = useUi();
  const close = () => {
    setUploadOpen(false);
  };
  return (
    <Dialog open={uploadOpen} onClose={close} label="Upload a page" className="dialog-upload">
      <UploadForm close={close} />
    </Dialog>
  );
}
