import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { expect, it, vi } from "vitest";
import { testService } from "tests/helpers/renderAuthApp";
import { AuthProvider } from "@ds/auth/AuthProvider";
import { Login } from "@ds/auth/pages/Login";

const show = (props: { showGoogle?: boolean }, service = testService()) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthProvider service={service}>
        <MemoryRouter>
          <Login {...props} />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );

it("shows Continue with Google by default", () => {
  show({});
  expect(screen.getByRole("button", { name: "Continue with Google" })).toBeTruthy();
});

it("hides Continue with Google with showGoogle={false}", () => {
  show({ showGoogle: false });
  expect(screen.getByRole("button", { name: "Log in" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Continue with Google" })).toBeNull();
});

it("shows a safe sign-in error when reading the redirect result rejects", async () => {
  const service = testService();
  vi.spyOn(service, "consumeRedirectError").mockRejectedValue(new Error("raw provider detail"));
  show({}, service);
  expect(await screen.findByText("Something went wrong. Please try again.")).toBeInTheDocument();
  expect(screen.queryByText("raw provider detail")).not.toBeInTheDocument();
});
