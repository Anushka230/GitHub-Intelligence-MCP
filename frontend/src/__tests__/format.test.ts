import { describe, expect, it } from "vitest";
import { formatDuration, formatNumber, parseRepoRef, timeAgo } from "../format";

describe("format", () => {
  it.each([
    [350, "350 ms"],
    [4200, "4.2 s"],
    [159_597, "2 min 40 s"],
  ])("formats %i ms as %s", (ms, text) => expect(formatDuration(ms)).toBe(text));

  it("formats numbers with separators", () => expect(formatNumber(1387)).toBe("1,387"));

  it("says how long ago", () => {
    const now = new Date("2026-12-23T12:00:00Z");
    expect(timeAgo("2026-12-23T11:59:30Z", now)).toBe("just now");
    expect(timeAgo("2026-12-23T11:15:00Z", now)).toBe("45 min ago");
    expect(timeAgo("2026-12-23T07:00:00Z", now)).toBe("5 h ago");
    expect(timeAgo("2026-12-20T12:00:00Z", now)).toBe("3 d ago");
    expect(timeAgo("not a date", now)).toBe("");
  });

  it.each([
    ["octo/demo", ["octo", "demo"]],
    ["  octo/demo  ", ["octo", "demo"]],
    ["https://github.com/octo/demo", ["octo", "demo"]],
    ["https://github.com/octo/demo.git", ["octo", "demo"]],
    ["https://github.com/octo/demo/issues/4", ["octo", "demo"]],
    ["octo", null],
    ["a b/c", null],
    ["", null],
    ["octo/de mo", null],
  ])("reads the repository from %j", (text, expected) => expect(parseRepoRef(text)).toEqual(expected));
});
