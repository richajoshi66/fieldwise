import type { FieldStatus } from "../api/schemas";

type Shown = FieldStatus | "completed" | "received" | "processing" | "failed";

const TEXT: Record<Shown, string> = {
  auto_accepted: "Automated",
  needs_review: "Needs review",
  confirmed: "Confirmed",
  corrected: "Corrected",
  completed: "Completed",
  received: "Queued",
  processing: "Reading",
  failed: "Failed",
};

function Icon({ status }: { status: Shown }) {
  switch (status) {
    case "received":
      return <path d="M6 2.5V6l2.5 1.5" />;
    case "processing":
      return <path d="M2 6h8M2 3.5h8M2 8.5h5" />;
    case "failed":
      return <path d="M3 3l6 6M9 3l-6 6" />;
    case "needs_review":
      return <circle cx="6" cy="6" r="3" />;
    case "auto_accepted":
      return <path d="M2 3l3.5 3L2 9M6.5 3L10 6l-3.5 3" />;
    case "corrected":
      return <path d="M2.5 9.5l1-3 5-5 2 2-5 5z" />;
    default:
      return <path d="M2 6.5l2.5 2.5L10 3.5" />;
  }
}

export function StatusPill({ status }: { status: string }) {
  const known = (status in TEXT ? status : "needs_review") as Shown;
  return (
    <span className={`pill pill-${known}`}>
      <svg viewBox="0 0 12 12" aria-hidden="true">
        <Icon status={known} />
      </svg>
      {TEXT[known]}
    </span>
  );
}
