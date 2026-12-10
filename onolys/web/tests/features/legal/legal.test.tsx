import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "../../helpers/renderApp";

const h1 = (name: string) => screen.findByRole("heading", { level: 1, name });

describe("legal pages", () => {
  it.each([
    ["/privacy", "Privacy Policy", "2026-12-04"],
    ["/terms", "Terms of Service", "2026-11-23"],
  ])("%s renders signed out with its own updated date", async (path, heading, updated) => {
    await renderApp(path);
    await h1(heading);
    expect(screen.getByText(`Last updated: ${updated}`)).toBeInTheDocument();
  });

  it.each([
    ["/privacy", "Privacy Policy"],
    ["/terms", "Terms of Service"],
  ])("%s is reachable when signed in (no redirect)", async (path, heading) => {
    await renderApp(path, { user: { email: "a@clinic.org", verified: true } });
    await h1(heading);
  });

  it("attributes the MITI 4.2.1 manual in Terms", async () => {
    await renderApp("/terms");
    await h1("Terms of Service");
    const main = within(screen.getByRole("main"));
    const manual = main.getByRole("link", { name: "Motivational Interviewing Treatment Integrity Coding Manual 4.2.1" });
    expect(manual).toHaveAttribute("href", "https://casaa.unm.edu/assets/docs/miti4_21.pdf");
    expect(manual.closest("p")).toHaveTextContent(/Moyers.*Manuel.*Ernst.*revised June 2015/);
  });

  it("privacy page states the four data-control commitments", async () => {
    await renderApp("/privacy");
    await h1("Privacy Policy");
    const main = screen.getByRole("main");
    expect(within(main).getByText(/stored only for you/i)).toBeInTheDocument();
    expect(within(main).getByText(/no other user can access/i)).toBeInTheDocument();
    expect(within(main).getByText(/full control over your data/i)).toBeInTheDocument();
    expect(within(main).getByText(/delete your data at any time/i)).toBeInTheDocument();
  });
});

describe("privacy accuracy", () => {
  it("covers interview audio and what deletion keeps", async () => {
    await renderApp("/privacy");
    await h1("Privacy Policy");
    const main = within(screen.getByRole("main"));
    expect(main.getByText(/streamed to a third-party AI provider/i)).toBeInTheDocument();
    expect(main.getByText(/are kept\. To remove/i)).toBeInTheDocument();
    expect(main.getByText(/our cloud hosting provider: sign-in, database, file storage and speech-to-text/i)).toBeInTheDocument();
    expect(main.getByText(/third-party frontier AI model providers.*identify the clinician.*prohibit using your data to train/i)).toBeInTheDocument();
  });

  it("discloses analytics data, cookies and consent controls", async () => {
    await renderApp("/privacy");
    await h1("Privacy Policy");
    const main = within(screen.getByRole("main"));
    expect(main.getByRole("heading", { level: 2, name: "Analytics and cookies" })).toBeInTheDocument();
    expect(main.getByText(/Google Analytics/)).toHaveTextContent(/named pages.*steps succeed or fail.*click.*device.*browser.*approximate location.*one-way hashed account ID/i);
    expect(main.getByText(/does not receive/i)).toHaveTextContent(/email addresses, names, session titles or IDs, change goals, file names, transcripts or raw account IDs/i);
    expect(main.getByText("_ga")).toBeInTheDocument();
    expect(main.getByText("_ga_*")).toBeInTheDocument();
    expect(main.getByText(/on by default/i)).toHaveTextContent(/Accept.*Decline.*Settings.*stops collection and deletes/i);
    expect(main.getByText(/advertising/i)).toHaveTextContent(/do not use analytics for advertising or enable Google signals/i);
    expect(main.getByText(/local storage/i)).toHaveTextContent(/keep you signed in.*theme.*analytics choice/i);
  });
});

describe("footer", () => {
  it.each([[undefined], [{ email: "a@clinic.org", verified: true }]])("shows legal links and copyright (%o)", async (user) => {
    await renderApp("/sample", user ? { user } : {});
    await screen.findByRole("heading", { level: 1, name: "Sample report" });
    const footer = screen.getByRole("contentinfo");
    expect(within(footer).getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(within(footer).getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
    const contact = within(footer).getByRole("link", { name: "Contact" });
    expect(contact).toHaveAttribute("href", expect.stringMatching(/^mailto:/));
    const sample = within(footer).getByRole("link", { name: "Sample report" });
    expect(sample).toHaveAttribute("href", "/sample");
    expect(sample).toHaveAttribute("target", "_blank");
    expect(sample).toHaveAttribute("rel", "noopener noreferrer");
    const links = within(within(footer).getByRole("navigation", { name: "Footer" })).getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual(["Privacy", "Terms", "Contact", "Sample report"]);
    expect(within(footer).getAllByRole("link")).toHaveLength(4);
    const copyright = within(footer).getByText(`© ${new Date().getFullYear()} Onolys`);
    expect(copyright.parentElement).toBe(within(footer).getByRole("navigation", { name: "Footer" }));
    expect(links.map((link) => link.getAttribute("data-track"))).toEqual([
      "footer_privacy", "footer_terms", "footer_contact", "footer_sample",
    ]);
    expect(within(footer).getByRole("button", { name: /Theme:/ }).closest("[data-track]")).toHaveAttribute("data-track", "theme_toggle");
    expect(within(footer).getByText("Not official MITI coding")).toBeInTheDocument();
    expect(within(footer).getByText("Use it to practice and prepare")).toBeInTheDocument();
    expect(within(footer).getByText("Role-play or de-identified recordings only")).toBeInTheDocument();
    expect(footer).not.toHaveTextContent("Questions?");
    expect(footer).not.toHaveTextContent("All rights reserved");
    expect(footer.querySelectorAll("[style]")).toHaveLength(0);
  });
});
