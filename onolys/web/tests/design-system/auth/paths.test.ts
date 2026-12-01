import { describe, expect, it } from "vitest";
import * as auth from "@ds/auth";

describe("AUTH_PATHS", () => {
  it("fixes the five sign-in routes", () => {
    expect(auth.AUTH_PATHS).toEqual({
      login: "/login",
      signup: "/signup",
      forgotPassword: "/forgot-password",
      verifyEmail: "/verify-email",
      action: "/auth/action",
    });
  });
});
