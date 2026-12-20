import { useId, useState } from "react";
import { url } from "../../api/client";
import type { DocumentDetail, Field } from "../../api/schemas";

interface Props {
  document: DocumentDetail;
  active: Field | undefined;
  zoom: boolean;
  allBoxes: boolean;
  onSelect: (name: string) => void;
  onToggleZoom: () => void;
  onToggleBoxes: () => void;
}

/** Scale and offset (as fractions of the page) that bring a box to the middle. */
function focusTransform(box: readonly [number, number, number, number] | undefined) {
  if (!box) return "none";
  const [x0, y0, x1, y1] = box;
  const scale = Math.min(2.6, Math.max(1.4, 0.45 / Math.max(x1 - x0, (y1 - y0) * 3, 0.01)));
  const cx = (x0 + x1) / 2;
  const cy = (y0 + y1) / 2;
  // Applied right to left: move the box centre to the page centre, then scale about it.
  return `scale(${scale}) translate(${(0.5 - cx) * 100}%, ${(0.5 - cy) * 100}%)`;
}

export function PageViewer(props: Props) {
  const { document, active, zoom, allBoxes, onSelect } = props;
  const [loaded, setLoaded] = useState(false);
  const maskId = useId();
  const box = active?.provenance?.box;
  const grounded = document.fields.filter((f) => f.provenance);
  const ratio = document.page.height / document.page.width;

  return (
    <figure className="viewer" aria-label={`Page 1 of ${document.reference}`}>
      <div className="viewer-toolbar">
        <button
          type="button"
          className="tool"
          aria-pressed={zoom}
          onClick={props.onToggleZoom}
          title="Zoom to the field (Z)"
        >
          <svg viewBox="0 0 20 20" aria-hidden="true">
            <circle cx="8.5" cy="8.5" r="5.5" />
            <path d="M13 13l4 4M6 8.5h5M8.5 6v5" />
          </svg>
          Zoom
          <kbd>Z</kbd>
        </button>
        <button
          type="button"
          className="tool"
          aria-pressed={allBoxes}
          onClick={props.onToggleBoxes}
          title="Show every field found on the page (B)"
        >
          <svg viewBox="0 0 20 20" aria-hidden="true">
            <rect x="3" y="4" width="8" height="4" />
            <rect x="9" y="12" width="8" height="4" />
          </svg>
          All fields
          <kbd>B</kbd>
        </button>
      </div>
      <div className="viewer-frame">
        <div
          className={`viewer-page${zoom && box ? " is-zoomed" : ""}`}
          style={{ aspectRatio: `${document.page.width} / ${document.page.height}` }}
        >
          <div
            className="viewer-transform"
            style={{ transform: zoom ? focusTransform(box) : "none" }}
          >
            <img
              src={url(document.page.image_url)}
              alt={`Scanned page of ${document.reference}`}
              onLoad={() => {
                setLoaded(true);
              }}
              className={loaded ? "is-loaded" : undefined}
            />
            <svg
              className="overlay"
              viewBox={`0 0 1 ${ratio}`}
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <defs>
                <mask id={maskId}>
                  <rect x="0" y="0" width="1" height={ratio} fill="white" />
                  {box && (
                    <rect
                      className="spot-hole"
                      x={box[0] - 0.012}
                      y={(box[1] - 0.006) * ratio}
                      width={box[2] - box[0] + 0.024}
                      height={(box[3] - box[1] + 0.012) * ratio}
                      rx="0.008"
                      fill="black"
                    />
                  )}
                </mask>
              </defs>
              {box && (
                <rect
                  className="spot-dim"
                  width="1"
                  height={ratio}
                  mask={`url(#${CSS.escape(maskId)})`}
                />
              )}
              {grounded.map((f) => {
                const [x0, y0, x1, y1] = f.provenance?.box ?? [0, 0, 0, 0];
                const isActive = f.name === active?.name;
                if (!isActive && !allBoxes) return null;
                return (
                  <rect
                    key={f.name}
                    className={`field-box box-${f.status}${isActive ? " is-active" : ""}`}
                    x={x0 - 0.008}
                    y={(y0 - 0.004) * ratio}
                    width={x1 - x0 + 0.016}
                    height={(y1 - y0 + 0.008) * ratio}
                    rx="0.006"
                    vectorEffect="non-scaling-stroke"
                    onClick={() => {
                      onSelect(f.name);
                    }}
                  />
                );
              })}
            </svg>
            {loaded && <span className="scanline" aria-hidden="true" />}
          </div>
        </div>
        {active && !box && (
          <p className="viewer-note" role="note">
            <strong>{active.label}</strong>{" "}
            {active.value === null
              ? "was not read from this page."
              : "could not be found on the page: a reason for doubt."}
          </p>
        )}
      </div>
    </figure>
  );
}
