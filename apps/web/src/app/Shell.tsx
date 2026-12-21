import { useEffect } from "react";
import { Link, NavLink, Route, Routes } from "react-router";
import { AutomationPage } from "../features/automation";
import { CommandPalette, ShortcutsDialog } from "../features/command";
import { ModelsPage } from "../features/models";
import { QueuePage } from "../features/queue";
import { UploadDialog } from "../features/upload";
import { WorkbenchPage } from "../features/workbench";
import { isTyping } from "../lib/review";
import { useUi } from "./ui";

export function Logo() {
  return (
    <svg className="logo" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" className="logo-plate" />
      <path d="M7 22.5h18" className="logo-scale" />
      <path
        d="M10 22.5v-3.5M13 22.5v-2M16 22.5v-5M19 22.5v-2M22 22.5v-3.5"
        className="logo-scale"
      />
      <path d="M16 7l3.2 6.2h-6.4z" className="logo-pointer" />
    </svg>
  );
}

export function Shell() {
  const { setPaletteOpen, setHelpOpen, setUploadOpen, paletteOpen, helpOpen, uploadOpen } = useUi();

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen(true);
        return;
      }
      if (isTyping(event) || paletteOpen || helpOpen || uploadOpen) return;
      if (event.key === "?") {
        event.preventDefault();
        setHelpOpen(true);
      }
      if (event.key.toLowerCase() === "u" && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        setUploadOpen(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  }, [setPaletteOpen, setHelpOpen, setUploadOpen, paletteOpen, helpOpen, uploadOpen]);

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <Link to="/" className="brand" aria-label="Fieldwise, review queue">
          <Logo />
          <span>Fieldwise</span>
        </Link>
        <nav className="nav" aria-label="Main">
          <NavLink to="/" end>
            Queue
          </NavLink>
          <NavLink to="/automation">Automation</NavLink>
          <NavLink to="/models">Models</NavLink>
        </nav>
        <div className="topbar-tools">
          <button
            type="button"
            className="button button-primary upload-button"
            onClick={() => {
              setUploadOpen(true);
            }}
          >
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <path d="M10 14V3.5M5.5 8L10 3.5 14.5 8M4 16.5h12" />
            </svg>
            <span className="upload-label">Upload</span>
          </button>
          <button
            type="button"
            className="search-button"
            onClick={() => {
              setPaletteOpen(true);
            }}
          >
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <circle cx="8.5" cy="8.5" r="5.5" />
              <path d="M13 13l4 4" />
            </svg>
            <span className="search-label">Jump to…</span>
            <kbd>Ctrl K</kbd>
          </button>
          <button
            type="button"
            className="icon-button help-button"
            aria-label="Keyboard shortcuts"
            onClick={() => {
              setHelpOpen(true);
            }}
          >
            ?
          </button>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        <Routes>
          <Route path="/" element={<QueuePage />} />
          <Route path="/documents/:id" element={<WorkbenchPage />} />
          <Route path="/automation" element={<AutomationPage />} />
          <Route path="/models" element={<ModelsPage />} />
          <Route
            path="*"
            element={
              <section className="page empty-state">
                <h1>Nothing here</h1>
                <Link to="/">Back to the queue</Link>
              </section>
            }
          />
        </Routes>
      </main>
      <CommandPalette />
      <ShortcutsDialog />
      <UploadDialog />
    </>
  );
}
