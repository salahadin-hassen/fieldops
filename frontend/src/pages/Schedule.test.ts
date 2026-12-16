import { describe, expect, it } from "vitest";
import { place } from "./Schedule";

describe("schedule board placement", () => {
  const day = new Date(2030, 0, 1);
  const at = (h: number, m = 0) => new Date(2030, 0, 1, h, m).toISOString();

  it("positions a job within the 06:00–20:00 window", () => {
    expect(place(day, at(9), at(11))).toEqual({ left: (3 / 14) * 100, width: (2 / 14) * 100 });
  });

  it("clamps work that runs past the edges and hides work on other days", () => {
    expect(place(day, at(5), at(7))).toEqual({ left: 0, width: (1 / 14) * 100 });
    expect(place(day, at(21), at(22))).toBeNull();
  });
});
