import { describe, expect, it } from "vitest";
import { allowedQuery, routeTemplate } from "@/app/analytics/routeTemplate";
import { ROUTES } from "@/constants";

const routeExamples = {
  home: "/",
  new: "/new",
  signup: "/signup",
  login: "/login",
  forgotPassword: "/forgot-password",
  verifyEmail: "/verify-email",
  sessions: "/sessions",
  sessionNew: "/sessions/new",
  session: "/sessions/abc123",
  report: "/sessions/abc123/reports/2",
  interviewNew: "/interviews/new",
  interview: "/interviews/xyz456",
  settings: "/settings",
  authAction: "/auth/action",
  privacy: "/privacy",
  terms: "/terms",
  sample: "/sample",
  notFound: "/unknown",
} satisfies Record<keyof typeof ROUTES, string>;

describe("analytics route templates", () => {
  it.each(Object.keys(routeExamples) as (keyof typeof ROUTES)[])("covers the %s route", (name) => {
    const expected = name === "home" || name === "notFound" ? "/not-found" : ROUTES[name];
    expect(routeTemplate(routeExamples[name])).toBe(expected);
  });

  it.each([
    ["/sessions/NEW/", "/sessions/new"],
    ["/interviews/NEW/", "/interviews/new"],
    ["/sessions/abc123/reports/2?x=1#notes", "/sessions/:id/reports/:version"],
    ["/sessions/patient%2Fname?next=/settings", "/sessions/:id"],
    ["/auth/action?oobCode=secret#reset", "/auth/action"],
    ["/sessions/abc123/unexpected", "/not-found"],
    ["/settings/private", "/not-found"],
    ["/private/patient@example.test?token=secret#private-note", "/not-found"],
    ["*", "/not-found"],
  ])("converts %s to %s", (path, expected) => {
    expect(routeTemplate(path)).toBe(expected);
  });
});

describe("analytics query allowlist", () => {
  it("preserves the approved campaign parameters and removes all other keys", () => {
    expect(allowedQuery(
      "?utm_source=a&next=%2Fsettings&ref=b&from=recording&"
      + "utm_medium=c&UTM_SOURCE=private&utm_campaign=d&utm_term=e&"
      + "utm_content=f&utm_id=g&utm_extra=private&oobCode=secret",
    )).toBe("?utm_source=a&ref=b&utm_medium=c&utm_campaign=d&utm_term=e&utm_content=f&utm_id=g");
  });

  it("preserves repeated approved keys and safely encodes their values", () => {
    expect(allowedQuery("?ref=a%26b&ref=a%20b")).toBe("?ref=a%26b&ref=a+b");
  });

  it.each(["", "?", "?email=patient%40example.test", "?next=%2Fsettings&oobCode=secret"])(
    "returns an empty string when no parameter is approved (%s)",
    (search) => expect(allowedQuery(search)).toBe(""),
  );
});
