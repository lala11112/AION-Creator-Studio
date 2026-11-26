import { describe, expect, it } from "vitest";
import { nextTabIndex } from "./dialogRules";

// Keyboard movement for the settings tablist (review U-10).
describe("tab keyboard movement", () => {
  it("moves with the arrow keys and wraps around", () => {
    expect(nextTabIndex(0, "ArrowRight", 3)).toBe(1);
    expect(nextTabIndex(2, "ArrowRight", 3)).toBe(0);
    expect(nextTabIndex(0, "ArrowLeft", 3)).toBe(2);
    expect(nextTabIndex(1, "ArrowLeft", 3)).toBe(0);
  });

  it("jumps to the ends with Home and End", () => {
    expect(nextTabIndex(1, "Home", 3)).toBe(0);
    expect(nextTabIndex(0, "End", 3)).toBe(2);
  });

  it("ignores every other key", () => {
    expect(nextTabIndex(1, "Enter", 3)).toBeNull();
    expect(nextTabIndex(1, "a", 3)).toBeNull();
  });
});
