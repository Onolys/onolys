import { describe, expect, it } from "vitest";
import type { RouteObject } from "react-router";
import { routes } from "@/app/routes";
import { ROUTES, interviewPath, reportPath, sessionPath } from "@/constants";

function paths(list: RouteObject[]): string[] {
  return list.flatMap((r) => [...(r.path ? [r.path] : []), ...paths(r.children ?? [])]);
}

describe("ROUTES", () => {
  it("lists exactly the paths of the router's route table", () => {
    expect(Object.values(ROUTES).sort()).toEqual(paths(routes).sort());
  });

  it("builds concrete paths that match their patterns", () => {
    expect(sessionPath("a1")).toBe("/sessions/a1");
    expect(reportPath("a1", 3)).toBe("/sessions/a1/reports/3");
    expect(interviewPath("i1")).toBe("/interviews/i1");
  });
});
