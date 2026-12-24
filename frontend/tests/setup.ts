import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, expect, vi } from "vitest";
import { tracking } from "./tracking";

let storageSpy: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  // Only Date is faked so user-event and testing-library timers keep working.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-19T12:00:00"));
  tracking.unexpected = [];
  // The site opens on the major choice without this (specs/major-choice.md, section 5).
  window.history.replaceState(null, "", "/?major=cs");
  storageSpy = vi.spyOn(Storage.prototype, "setItem");
  if (!Element.prototype.scrollIntoView) {
    Element.prototype.scrollIntoView = () => {};
  }
  // jsdom only logs "Not implemented" for scrollTo.
  window.scrollTo = () => {};
});

afterEach(() => {
  cleanup();
  // AC-33: nothing stored and no unexpected requests, in any test.
  const unexpected = [...tracking.unexpected];
  const stored = storageSpy.mock.calls.length;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
  expect(unexpected, "unexpected network requests").toEqual([]);
  expect(stored, "localStorage/sessionStorage writes").toBe(0);
});
