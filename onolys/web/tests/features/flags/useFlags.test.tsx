import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderPage } from "tests/helpers/renderPage";
import { server } from "tests/helpers/server";
import { me, respond } from "tests/helpers/api";
import { useFlags } from "@/features/flags/useFlags";
import { FLAG_DEFAULTS } from "@/constants";

const USER = { email: "rater@clinic.org", verified: true };

/** Prints what the hook returns so a test can read it off the page. */
function Probe() {
  const { flags, isPending } = useFlags();
  return <p>{isPending ? "pending" : `ai_interview=${flags.ai_interview}`}</p>;
}

describe("useFlags", () => {
  it("defaults every flag on", () => {
    expect(FLAG_DEFAULTS).toEqual({ ai_interview: true });
  });

  it("returns the values from /me once it answers", async () => {
    server.use(respond.me(me({ ai_interview: false })));
    await renderPage(<Probe />, "/probe", { user: USER });
    expect(screen.getByText("pending")).toBeInTheDocument();
    expect(await screen.findByText("ai_interview=false")).toBeInTheDocument();
  });

  it("falls back to the code defaults when /me fails, without retrying", async () => {
    let calls = 0;
    server.use(
      http.get("*/v1/me", () => {
        calls += 1;
        return HttpResponse.json({ message: "boom" }, { status: 500 });
      }),
    );
    await renderPage(<Probe />, "/probe", { user: USER });
    expect(await screen.findByText("ai_interview=true")).toBeInTheDocument();
    expect(calls).toBe(1);
  });
});
