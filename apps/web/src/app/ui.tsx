import { createContext, use, useCallback, useMemo, useRef, useState, type ReactNode } from "react";

interface Ui {
  paletteOpen: boolean;
  setPaletteOpen: (open: boolean) => void;
  helpOpen: boolean;
  setHelpOpen: (open: boolean) => void;
  uploadOpen: boolean;
  setUploadOpen: (open: boolean) => void;
  revealKey: boolean;
  toggleRevealKey: () => void;
  /** Read a short message to screen-reader users. */
  announce: (message: string) => void;
}

const UiContext = createContext<Ui | null>(null);

export function UiProvider({ children }: { children: ReactNode }) {
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [revealKey, setRevealKey] = useState(false);
  const [message, setMessage] = useState("");
  const flip = useRef(false);

  const announce = useCallback((text: string) => {
    // Alternate a trailing space so a repeated message is still read out.
    flip.current = !flip.current;
    setMessage(flip.current ? text : `${text} `);
  }, []);
  const toggleRevealKey = useCallback(() => {
    setRevealKey((v) => !v);
  }, []);

  const value = useMemo(
    () => ({
      paletteOpen,
      setPaletteOpen,
      helpOpen,
      setHelpOpen,
      uploadOpen,
      setUploadOpen,
      revealKey,
      toggleRevealKey,
      announce,
    }),
    [paletteOpen, helpOpen, uploadOpen, revealKey, toggleRevealKey, announce],
  );
  return (
    <UiContext value={value}>
      {children}
      <p className="visually-hidden" aria-live="polite" role="status">
        {message}
      </p>
    </UiContext>
  );
}

export function useUi(): Ui {
  const ui = use(UiContext);
  if (!ui) throw new Error("useUi outside UiProvider");
  return ui;
}
