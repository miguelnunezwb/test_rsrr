import { describe, expect, it } from "vitest";
import { usernameFromEmail } from "../server/src/auth.ts";
import { workspaceUrl } from "../server/src/paths.ts";

describe("usernameFromEmail", () => {
  it("keeps the part before @", () => {
    expect(usernameFromEmail("ldahlin@worldbank.org")).toBe("ldahlin");
  });
});

describe("workspaceUrl", () => {
  it("adds https when the host has no scheme", () => {
    const previous = process.env.DATABRICKS_HOST;
    process.env.DATABRICKS_HOST = "adb-example.azuredatabricks.net";
    delete process.env.DATABRICKS_WORKSPACE_URL;
    try {
      expect(workspaceUrl()).toBe("https://adb-example.azuredatabricks.net");
    } finally {
      if (previous == null) delete process.env.DATABRICKS_HOST;
      else process.env.DATABRICKS_HOST = previous;
    }
  });
});
