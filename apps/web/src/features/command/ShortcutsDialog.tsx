import { useUi } from "../../app/ui";
import { Dialog } from "../../components/Dialog";

const GROUPS: { title: string; keys: [string[], string][] }[] = [
  {
    title: "Anywhere",
    keys: [
      [["Ctrl", "K"], "Jump to a document or command"],
      [["U"], "Upload a document"],
      [["?"], "These shortcuts"],
    ],
  },
  {
    title: "Queue",
    keys: [
      [["J"], "Next document"],
      [["K"], "Previous document"],
      [["Enter"], "Open it"],
    ],
  },
  {
    title: "Document",
    keys: [
      [["J"], "Next field"],
      [["K"], "Previous field"],
      [["N"], "Next field that needs review"],
      [["Enter"], "Accept the field"],
      [["E"], "Correct the field"],
      [["Esc"], "Cancel the correction"],
      [["Z"], "Zoom to the field on the page"],
      [["B"], "Show every field on the page"],
      [["R"], "Show the dataset’s answer key"],
      [["["], "Previous document"],
      [["]"], "Next document"],
    ],
  },
];

export function ShortcutsDialog() {
  const { helpOpen, setHelpOpen } = useUi();
  const close = () => {
    setHelpOpen(false);
  };
  return (
    <Dialog open={helpOpen} onClose={close} label="Keyboard shortcuts" className="dialog-help">
      <div className="help">
        <header className="help-head">
          <h2>Keyboard shortcuts</h2>
          <button type="button" className="icon-button" aria-label="Close" onClick={close}>
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <path d="M5 5l10 10M15 5L5 15" />
            </svg>
          </button>
        </header>
        <div className="help-groups">
          {GROUPS.map((g) => (
            <section key={g.title}>
              <h3>{g.title}</h3>
              <dl>
                {g.keys.map(([keys, text]) => (
                  <div key={text} className="help-row">
                    <dt>
                      {keys.map((k) => (
                        <kbd key={k}>{k}</kbd>
                      ))}
                    </dt>
                    <dd>{text}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      </div>
    </Dialog>
  );
}
