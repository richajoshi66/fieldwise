import { describe, expect, it } from "vitest";
import { checkUpload, MAX_UPLOAD_BYTES, megabytes } from "./upload";

describe("checkUpload", () => {
  it("accepts JPEG, PNG and WebP within the limit", () => {
    for (const type of ["image/jpeg", "image/png", "image/webp"]) {
      expect(checkUpload({ type, size: 200_000 })).toBeNull();
    }
  });

  it("refuses other types, saying PDFs are not supported", () => {
    expect(checkUpload({ type: "application/pdf", size: 10 })).toMatch(/PDFs are not supported/);
  });

  it("refuses files over the limit and empty files", () => {
    expect(checkUpload({ type: "image/png", size: MAX_UPLOAD_BYTES + 1 })).toMatch(/limit/);
    expect(checkUpload({ type: "image/png", size: 0 })).toMatch(/empty/);
  });
});

describe("megabytes", () => {
  it("shows one decimal below ten megabytes", () => {
    expect(megabytes(2_450_000)).toBe("2.5 MB");
    expect(megabytes(12_000_000)).toBe("12 MB");
    expect(megabytes(84_300)).toBe("84 KB");
  });
});
