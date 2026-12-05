import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderPage } from "tests/helpers/renderPage";
import { server } from "tests/helpers/server";
import { me, respond } from "tests/helpers/api";
import * as constants from "@/constants";
import { useFlags } from "@/features/flags/useFlags";

const USER = { email: "rater@clinic.org", verified: true };

/** Prints what the hook returns so a test can read it off the page. */
function Probe() {
  const { flags, isPending } = useFlags();
  return <p>{isPending ? "pending" : `ai_interview=${flags.ai_interview === true} app_access=${flags.app_access === true}`}</p>;
}

describe("useFlags", () => {
  it("has no code defaults", () => {
    expect("FLAG_DEFAULTS" in constants).toBe(false);
  });

  it("returns the values from /me once it answers", async () => {
    server.use(respond.me(me({ ai_interview: false, app_access: true })));
    await renderPage(<Probe />, "/probe", { user: USER });
    expect(screen.getByText("pending")).toBeInTheDocument();
    expect(await screen.findByText("ai_interview=false app_access=true")).toBeInTheDocument();
  });

  it("reads a flag /me does not return as off", async () => {
    server.use(http.get("*/v1/me", () => HttpResponse.json({ flags: { ai_interview: true } })));
    await renderPage(<Probe />, "/probe", { user: USER });
    expect(await screen.findByText("ai_interview=true app_access=false")).toBeInTheDocument();
  });

  it("reads every flag as off when /me fails, without retrying", async () => {
    let calls = 0;
    server.use(
      http.get("*/v1/me", () => {
        calls += 1;
        return HttpResponse.json({ message: "boom" }, { status: 500 });
      }),
    );
    await renderPage(<Probe />, "/probe", { user: USER });
    expect(await screen.findByText("ai_interview=false app_access=false")).toBeInTheDocument();
    expect(calls).toBe(1);
  });
});
