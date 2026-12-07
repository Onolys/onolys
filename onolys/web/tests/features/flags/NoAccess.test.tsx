import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CONTACT_EMAIL } from "@/config";
import { NoAccess } from "@/features/flags/NoAccess";
import { here, renderApp } from "tests/helpers/renderApp";

describe("NoAccess", () => {
  it("explains and links to the contact email, with no sign-in redirect", async () => {
    const { router } = await renderApp("/x", {
      user: { email: "rater@clinic.org", verified: true },
      routes: [{ path: "/x", element: <main><NoAccess /></main> }],
    });
    expect(screen.getByRole("heading", { level: 1, name: "No access yet" })).toBeInTheDocument();
    expect(screen.getByText(/You don't have access yet\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Contact us/ })).toHaveAttribute("href", `mailto:${CONTACT_EMAIL}`);
    expect(here(router)).toBe("/x");
  });
});
