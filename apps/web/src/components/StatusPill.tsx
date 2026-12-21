import type { FieldStatus } from "../api/schemas";

const TEXT: Record<FieldStatus | "completed", string> = {
  auto_accepted: "Automated",
  needs_review: "Needs review",
  confirmed: "Confirmed",
  corrected: "Corrected",
  completed: "Completed",
};

function Icon({ status }: { status: FieldStatus | "completed" }) {
  switch (status) {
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
  const known = (status in TEXT ? status : "needs_review") as FieldStatus | "completed";
  return (
    <span className={`pill pill-${known}`}>
      <svg viewBox="0 0 12 12" aria-hidden="true">
        <Icon status={known} />
      </svg>
      {TEXT[known]}
    </span>
  );
}
