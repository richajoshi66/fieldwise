import { useMemo, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import { useDocuments } from "../../api/hooks";
import { useUi } from "../../app/ui";
import { Dialog } from "../../components/Dialog";
import { percent } from "../../lib/format";

interface Command {
  id: string;
  label: string;
  hint?: string;
  run: () => void;
}

/** Every word of the query appears in the label, in any order. */
export function matchesQuery(label: string, query: string): boolean {
  const text = label.toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => text.includes(word));
}

function Palette({ close }: { close: () => void }) {
  const navigate = useNavigate();
  const ui = useUi();
  const documents = useDocuments("all");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState(0);

  const commands = useMemo<Command[]>(() => {
    const go = (path: string) => () => void navigate(path);
    const items = documents.data?.items ?? [];
    const firstOpen = items.find((d) => d.needs_review > 0);
    return [
      ...(firstOpen
        ? [
            {
              id: "next",
              label: "Review the next document",
              hint: firstOpen.reference,
              run: go(`/documents/${firstOpen.id}`),
            },
          ]
        : []),
      { id: "queue", label: "Go to the review queue", run: go("/") },
      {
        id: "upload",
        label: "Upload a document",
        hint: "U",
        run: () => {
          ui.setUploadOpen(true);
        },
      },
      { id: "models", label: "Compare models", hint: "Models", run: go("/models") },
      {
        id: "automation",
        label: "Set the accuracy target",
        hint: "Automation",
        run: go("/automation"),
      },
      {
        id: "key",
        label: ui.revealKey ? "Hide the answer key" : "Show the answer key",
        hint: "R",
        run: ui.toggleRevealKey,
      },
      {
        id: "help",
        label: "Keyboard shortcuts",
        hint: "?",
        run: () => {
          ui.setHelpOpen(true);
        },
      },
      ...items.map((d) => ({
        id: d.id,
        label: `Open ${d.reference}`,
        hint: d.needs_review
          ? `${d.needs_review} to review · lowest ${percent(d.lowest_confidence, 0)}`
          : d.status.replaceAll("_", " "),
        run: go(`/documents/${d.id}`),
      })),
    ];
  }, [documents.data, navigate, ui]);

  const shown = commands.filter((c) => matchesQuery(c.label, query)).slice(0, 50);
  const current = Math.min(selected, Math.max(shown.length - 1, 0));

  function run(command: Command | undefined) {
    if (!command) return;
    close();
    command.run();
  }

  function onKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setSelected((current + 1) % Math.max(shown.length, 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setSelected((current - 1 + shown.length) % Math.max(shown.length, 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      run(shown[current]);
    }
  }

  return (
    <div className="palette">
      <input
        className="palette-input"
        role="combobox"
        aria-expanded="true"
        aria-controls="palette-list"
        aria-activedescendant={shown[current] ? `cmd-${shown[current].id}` : undefined}
        aria-label="Command or document"
        placeholder="Type a command or a document, e.g. receipt 042"
        value={query}
        autoFocus
        onChange={(e) => {
          setQuery(e.target.value);
          setSelected(0);
        }}
        onKeyDown={onKey}
      />
      <ul id="palette-list" role="listbox" className="palette-list" aria-label="Results">
        {shown.map((c, i) => (
          <li
            key={c.id}
            id={`cmd-${c.id}`}
            role="option"
            aria-selected={i === current}
            className="palette-item"
            onPointerMove={() => {
              setSelected(i);
            }}
            onClick={() => {
              run(c);
            }}
          >
            <span>{c.label}</span>
            {c.hint && <span className="muted">{c.hint}</span>}
          </li>
        ))}
        {!shown.length && <li className="palette-empty">Nothing matches “{query}”.</li>}
      </ul>
    </div>
  );
}

export function CommandPalette() {
  const { paletteOpen, setPaletteOpen } = useUi();
  const close = () => {
    setPaletteOpen(false);
  };
  return (
    <Dialog open={paletteOpen} onClose={close} label="Jump to" className="dialog-palette">
      <Palette close={close} />
    </Dialog>
  );
}
