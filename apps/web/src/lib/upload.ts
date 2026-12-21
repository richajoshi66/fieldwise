// Checks made before an upload leaves the browser. The API enforces the same
// limits; checking here just saves a round trip and says what is wrong sooner.

export const MAX_UPLOAD_BYTES = 8_000_000;
export const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;

export function megabytes(bytes: number): string {
  if (bytes < 1_000_000) return `${Math.max(1, Math.round(bytes / 1000)).toString()} KB`;
  return `${(bytes / 1_000_000).toFixed(bytes < 10_000_000 ? 1 : 0)} MB`;
}

/** Why a file cannot be uploaded, or null if it can. */
export function checkUpload(file: { type: string; size: number }): string | null {
  if (!(ACCEPTED_TYPES as readonly string[]).includes(file.type)) {
    return "Choose a JPEG, PNG or WebP image. PDFs are not supported yet.";
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `That file is ${megabytes(file.size)}; the limit is ${megabytes(MAX_UPLOAD_BYTES)}.`;
  }
  if (file.size === 0) return "That file is empty.";
  return null;
}
