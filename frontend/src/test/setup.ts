import "@testing-library/jest-dom/vitest";
import { vi } from "vitest";

// jsdom doesn't implement layout/scrolling — every real browser has
// Element.scrollIntoView, jsdom doesn't. A no-op stub is standard
// practice for testing components (like AskPage's auto-scroll) that
// call it.
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = vi.fn();
}
