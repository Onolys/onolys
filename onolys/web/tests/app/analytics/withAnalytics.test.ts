import { AuthError, type AuthService } from "@ds/auth";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/errors";
import { identifyAnalyticsUser, track } from "@/app/analytics";
import { withAnalytics } from "@/app/analytics/withAnalytics";

vi.mock("@/app/analytics", () => ({ identifyAnalyticsUser: vi.fn(), track: vi.fn() }));

const email = "private@clinic.org";
const password = "private-password";
const actionCode = "private-action-code";
const next = "/sessions/private-session-id";
const changed = { signedIn: true };
const user = { uid: "private-user-id", email, displayName: null, emailVerified: true };

function makeService() {
  return {
    onAuthStateChanged: vi.fn((cb: Parameters<AuthService["onAuthStateChanged"]>[0]) => {
      cb(user);
      return () => {};
    }),
    signUp: vi.fn<AuthService["signUp"]>().mockResolvedValue(undefined),
    signIn: vi.fn<AuthService["signIn"]>().mockResolvedValue(undefined),
    signInWithGoogle: vi.fn<AuthService["signInWithGoogle"]>().mockResolvedValue(undefined),
    consumeRedirectError: vi.fn<AuthService["consumeRedirectError"]>().mockResolvedValue(undefined),
    sendPasswordReset: vi.fn<AuthService["sendPasswordReset"]>().mockResolvedValue(undefined),
    sendVerificationEmail: vi.fn<AuthService["sendVerificationEmail"]>().mockResolvedValue(undefined),
    refreshUser: vi.fn<AuthService["refreshUser"]>().mockResolvedValue(user),
    applyEmailVerification: vi.fn<AuthService["applyEmailVerification"]>().mockResolvedValue(undefined),
    checkEmailVerificationCode: vi.fn<AuthService["checkEmailVerificationCode"]>().mockResolvedValue(email),
    verifyPasswordResetCode: vi.fn<AuthService["verifyPasswordResetCode"]>().mockResolvedValue(email),
    confirmPasswordReset: vi.fn<AuthService["confirmPasswordReset"]>().mockResolvedValue(undefined),
    checkEmailChangeCode: vi.fn<AuthService["checkEmailChangeCode"]>().mockResolvedValue({ email, previousEmail: null }),
    applyEmailChange: vi.fn<AuthService["applyEmailChange"]>().mockResolvedValue(changed),
    getToken: vi.fn<AuthService["getToken"]>().mockResolvedValue("private-token"),
    signOut: vi.fn<AuthService["signOut"]>().mockResolvedValue(undefined),
  } satisfies AuthService;
}

beforeEach(() => vi.resetAllMocks());

describe("auth analytics", () => {
  const operations = [
    {
      method: "signUp", call: (s: AuthService) => s.signUp(email, password, next),
      args: [email, password, next], event: ["sign_up", { method: "email" }], step: "sign_up",
    },
    {
      method: "signIn", call: (s: AuthService) => s.signIn(email, password),
      args: [email, password], event: ["login", { method: "email" }], step: "login",
    },
    {
      method: "signInWithGoogle", call: (s: AuthService) => s.signInWithGoogle(),
      args: [], event: ["login", { method: "google" }], step: "google",
    },
    {
      method: "sendPasswordReset", call: (s: AuthService) => s.sendPasswordReset(email),
      args: [email], event: ["password_reset_requested", {}], step: "password_reset",
    },
    {
      method: "sendVerificationEmail", call: (s: AuthService) => s.sendVerificationEmail(next),
      args: [next], event: ["verification_email_sent", {}], step: "verification_email",
    },
    {
      method: "applyEmailVerification", call: (s: AuthService) => s.applyEmailVerification(actionCode),
      args: [actionCode], event: undefined, step: "verification_email",
    },
    {
      method: "confirmPasswordReset", call: (s: AuthService) => s.confirmPasswordReset(actionCode, password),
      args: [actionCode, password], event: ["password_reset_completed", {}], step: "password_reset",
    },
    {
      method: "applyEmailChange", call: (s: AuthService) => s.applyEmailChange(actionCode),
      args: [actionCode], event: ["email_change_applied", {}], step: "email_change", result: changed,
    },
  ] as const;

  it.each(operations)("preserves the arguments and result of $method on success", async ({ method, call, args, event, ...operation }) => {
    const service = makeService();
    await expect(call(withAnalytics(service))).resolves.toBe("result" in operation ? operation.result : undefined);
    expect(service[method].mock.calls).toEqual([args]);
    expect(service[method].mock.contexts[0]).toBe(service);
    expect(vi.mocked(track).mock.calls).toEqual(event ? [event] : []);
  });

  it.each(operations)("records $method rejection and rethrows the original error", async ({ method, call, step }) => {
    const service = makeService();
    const error = new AuthError("auth/network-request-failed");
    service[method].mockRejectedValue(error);
    await expect(call(withAnalytics(service))).rejects.toBe(error);
    expect(vi.mocked(track).mock.calls).toEqual([["auth_error", { step, reason: "network" }]]);
  });

  it("clears identity before recording successful logout", async () => {
    const service = makeService();
    await expect(withAnalytics(service).signOut()).resolves.toBeUndefined();
    expect(service.signOut.mock.contexts[0]).toBe(service);
    expect(identifyAnalyticsUser).toHaveBeenCalledExactlyOnceWith(undefined);
    expect(track).toHaveBeenCalledExactlyOnceWith("logout", {});
    expect(vi.mocked(identifyAnalyticsUser).mock.invocationCallOrder[0]).toBeLessThan(vi.mocked(track).mock.invocationCallOrder[0]);
  });

  it("preserves a logout failure and keeps the current identity", async () => {
    const service = makeService();
    const error = new AuthError("auth/network-request-failed");
    service.signOut.mockRejectedValue(error);
    await expect(withAnalytics(service).signOut()).rejects.toBe(error);
    expect(identifyAnalyticsUser).not.toHaveBeenCalled();
    expect(track).not.toHaveBeenCalled();
  });

  it("records a reported redirect failure once and returns the original code", async () => {
    const service = makeService();
    service.consumeRedirectError.mockResolvedValueOnce(email);
    const decorated = withAnalytics(service);
    await expect(decorated.consumeRedirectError()).resolves.toBe(email);
    await expect(decorated.consumeRedirectError()).resolves.toBeUndefined();
    expect(track).toHaveBeenCalledExactlyOnceWith("auth_error", { step: "google", reason: "other" });
  });

  it("preserves a rejection when consuming a redirect error", async () => {
    const service = makeService();
    const error = new AuthError("auth/popup-closed-by-user");
    service.consumeRedirectError.mockRejectedValue(error);
    await expect(withAnalytics(service).consumeRedirectError()).rejects.toBe(error);
    expect(track).toHaveBeenCalledExactlyOnceWith("auth_error", { step: "google", reason: "popup_closed" });
  });

  it.each([
    { method: "refreshUser", call: (s: AuthService) => s.refreshUser(), args: [], result: user },
    { method: "checkEmailVerificationCode", call: (s: AuthService) => s.checkEmailVerificationCode(actionCode), args: [actionCode], result: email },
    { method: "verifyPasswordResetCode", call: (s: AuthService) => s.verifyPasswordResetCode(actionCode), args: [actionCode], result: email },
  ] as const)("passes the silent $method call through without events on success or failure", async ({ method, call, args, result }) => {
    const service = makeService();
    const decorated = withAnalytics(service);
    await expect(call(decorated)).resolves.toBe(result);
    expect(service[method].mock.calls).toEqual([args]);
    expect(service[method].mock.contexts[0]).toBe(service);
    const error = new AuthError("auth/network-request-failed");
    service[method].mockRejectedValue(error);
    await expect(call(decorated)).rejects.toBe(error);
    expect(track).not.toHaveBeenCalled();
  });

  it("forwards observer, token and email change check methods with their original results", async () => {
    const service = makeService();
    const decorated = withAnalytics(service);
    const cb = vi.fn();
    const unsubscribe = decorated.onAuthStateChanged(cb);
    expect(cb).toHaveBeenCalledExactlyOnceWith(user);
    expect(unsubscribe).toBe(service.onAuthStateChanged.mock.results[0].value);
    await expect(decorated.getToken(true, user.uid)).resolves.toBe("private-token");
    await expect(decorated.checkEmailChangeCode(actionCode, "recoverEmail")).resolves.toEqual({ email, previousEmail: null });
    expect(service.getToken).toHaveBeenCalledExactlyOnceWith(true, user.uid);
    expect(service.getToken.mock.contexts[0]).toBe(service);
    expect(service.checkEmailChangeCode).toHaveBeenCalledExactlyOnceWith(actionCode, "recoverEmail");
    expect(track).not.toHaveBeenCalled();
  });

  it("preserves successful results and original failures even if analytics throws", async () => {
    const service = makeService();
    const decorated = withAnalytics(service);
    vi.mocked(track).mockImplementation(() => { throw new Error("analytics unavailable"); });
    const error = new ApiError(503, "email_unavailable", []);
    service.sendPasswordReset.mockRejectedValue(error);
    await expect(decorated.signIn(email, password)).resolves.toBeUndefined();
    await expect(decorated.sendPasswordReset(email)).rejects.toBe(error);
  });
});
