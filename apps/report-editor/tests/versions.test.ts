import { describe, expect, it } from "vitest";
import {
  preferredRunStamp,
  toRunStamp,
  uniqueVersionName,
} from "../server/src/versions.ts";

describe("toRunStamp", () => {
  it("turns an ISO run_timestamp into a compact UTC stamp", () => {
    expect(toRunStamp("2026-10-02T06:12:00.123456+00:00")).toBe(
      "20261002T061200Z",
    );
    expect(toRunStamp("2026-10-02T06:12:00Z")).toBe("20261002T061200Z");
  });
});

describe("preferredRunStamp", () => {
  it("keeps the later generate time when an old run file is also present", () => {
    expect(
      preferredRunStamp([
        "2026-10-04T23:04:22.991799+00:00",
        "2026-10-15T14:47:37.786200+00:00",
        "2026-10-15T14:50:28.807768+00:00",
      ]),
    ).toBe("20261015T145028Z");
  });
});

describe("uniqueVersionName", () => {
  it("keeps the base stamp when it is free", () => {
    expect(uniqueVersionName("20261002T061200Z", [])).toBe("20261002T061200Z");
  });

  it("appends _2 then _3 when the stamp is taken", () => {
    expect(
      uniqueVersionName("20261002T061200Z", ["20261002T061200Z"]),
    ).toBe("20261002T061200Z_2");
    expect(
      uniqueVersionName("20261002T061200Z", [
        "20261002T061200Z",
        "20261002T061200Z_2",
      ]),
    ).toBe("20261002T061200Z_3");
  });
});
