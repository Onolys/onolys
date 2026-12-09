/**
 * The one place sign-in code reads error codes. Firebase's SDK (and our own `AuthError`) raise `auth/...` codes;
 * this is the same pattern as the API codes in `src/api/errorCodes.ts`: a typed constant, one table with the
 * message and handling flags per code, and helpers. No raw provider message reaches the UI.
 */

import { MIN_PASSWORD_LENGTH } from "../constants";

export const AuthErrorCode = {
  WRONG_PASSWORD: "auth/wrong-password",
  INVALID_CREDENTIAL: "auth/invalid-credential",
  INVALID_LOGIN_CREDENTIALS: "auth/invalid-login-credentials",
  USER_NOT_FOUND: "auth/user-not-found",
  WEAK_PASSWORD: "auth/weak-password",
  EMAIL_ALREADY_IN_USE: "auth/email-already-in-use",
  INVALID_EMAIL: "auth/invalid-email",
  MISSING_EMAIL: "auth/missing-email",
  MISSING_PASSWORD: "auth/missing-password",
  ACCOUNT_EXISTS_WITH_DIFFERENT_CREDENTIAL: "auth/account-exists-with-different-credential",
  POPUP_BLOCKED: "auth/popup-blocked",
  OPERATION_NOT_ALLOWED: "auth/operation-not-allowed",
  INTERNAL_ERROR: "auth/internal-error",
  QUOTA_EXCEEDED: "auth/quota-exceeded",
  WEB_STORAGE_UNSUPPORTED: "auth/web-storage-unsupported",
  OPERATION_NOT_SUPPORTED: "auth/operation-not-supported-in-this-environment",
  TOO_MANY_REQUESTS: "auth/too-many-requests",
  NETWORK_REQUEST_FAILED: "auth/network-request-failed",
  POPUP_CLOSED_BY_USER: "auth/popup-closed-by-user",
  CANCELLED_POPUP_REQUEST: "auth/cancelled-popup-request",
  INVALID_ACTION_CODE: "auth/invalid-action-code",
  EXPIRED_ACTION_CODE: "auth/expired-action-code",
  USER_TOKEN_EXPIRED: "auth/user-token-expired",
  REQUIRES_RECENT_LOGIN: "auth/requires-recent-login",
  USER_DISABLED: "auth/user-disabled",
  UNKNOWN: "auth/unknown",
  /** Raised by our own email calls when the server-sent email did not go out. */
  EMAIL_UNAVAILABLE: "email/unavailable",
} as const;
export type AuthErrorCode = (typeof AuthErrorCode)[keyof typeof AuthErrorCode];

export interface MappedAuthError {
  message: string;
  /** Email already in use: the form offers a link to log in. */
  offerLogin?: boolean;
  /** The form field the message is about, so it can be marked invalid. */
  field?: "email" | "password" | "confirm";
}

/** What the sign-in screens show and do for one code. */
interface AuthPresentation extends MappedAuthError {
  /** The user closed the Google popup (or a second click replaced it): not an error worth showing. */
  popupCancel?: true;
  /** The popup cannot work here: fall back to a redirect sign-in. */
  popupFallback?: true;
  /** The email link itself is dead (invalid, expired or used), not a transient failure. */
  deadLink?: true;
  /** The credentials did not match an account. */
  badCredential?: true;
  /** Reset-password form: the failure says nothing about the account, so it is shown (others get the confirmation). */
  showOnReset?: true;
}

const GENERIC_AUTH_MESSAGE = "Something went wrong. Please try again.";
const BAD_CREDENTIAL: AuthPresentation = {
  message: "That email and password don't match. Try again or reset your password.",
  badCredential: true,
};
const DEAD_LINK: AuthPresentation = { message: "This link is invalid, has expired, or was already used.", deadLink: true };
const POPUP_UNAVAILABLE: AuthPresentation = {
  message: "Your browser is blocking what sign-in needs. Enable cookies and site storage, or try another browser.",
  popupFallback: true,
};
const SIGN_IN_SERVICE_TROUBLE: AuthPresentation = {
  message: "The sign-in service is having trouble. Try again in a few minutes.",
};
const LOGIN_AGAIN: AuthPresentation = { message: "Please log in again and retry." };
const GOOGLE_CANCELLED: AuthPresentation = { message: "Google sign-in was cancelled.", popupCancel: true };

const AUTH_ERRORS: Record<AuthErrorCode, AuthPresentation> = {
  [AuthErrorCode.WRONG_PASSWORD]: BAD_CREDENTIAL,
  [AuthErrorCode.INVALID_CREDENTIAL]: BAD_CREDENTIAL,
  [AuthErrorCode.USER_NOT_FOUND]: BAD_CREDENTIAL,
  [AuthErrorCode.INVALID_LOGIN_CREDENTIALS]: { message: GENERIC_AUTH_MESSAGE },
  [AuthErrorCode.WEAK_PASSWORD]: {
    message: `Use at least ${MIN_PASSWORD_LENGTH} characters for your password.`,
    field: "password",
  },
  [AuthErrorCode.EMAIL_ALREADY_IN_USE]: { message: "An account with this email already exists.", offerLogin: true },
  [AuthErrorCode.INVALID_EMAIL]: { message: "Enter a valid email address.", field: "email", showOnReset: true },
  [AuthErrorCode.MISSING_EMAIL]: { message: "Enter your email.", field: "email" },
  [AuthErrorCode.MISSING_PASSWORD]: { message: "Enter your password.", field: "password" },
  [AuthErrorCode.ACCOUNT_EXISTS_WITH_DIFFERENT_CREDENTIAL]: {
    message: "This email has a password account. Sign in with your password.",
  },
  [AuthErrorCode.POPUP_BLOCKED]: {
    message: "Your browser blocked the Google sign-in window. Allow pop-ups for this site and try again.",
    popupFallback: true,
  },
  [AuthErrorCode.OPERATION_NOT_ALLOWED]: { message: "This sign-in method isn't available. Contact support." },
  [AuthErrorCode.INTERNAL_ERROR]: SIGN_IN_SERVICE_TROUBLE,
  [AuthErrorCode.QUOTA_EXCEEDED]: SIGN_IN_SERVICE_TROUBLE,
  [AuthErrorCode.WEB_STORAGE_UNSUPPORTED]: POPUP_UNAVAILABLE,
  [AuthErrorCode.OPERATION_NOT_SUPPORTED]: POPUP_UNAVAILABLE,
  [AuthErrorCode.TOO_MANY_REQUESTS]: {
    message: "Too many attempts. Wait a few minutes and try again.",
    showOnReset: true,
  },
  [AuthErrorCode.EMAIL_UNAVAILABLE]: {
    message: "We couldn't send the email. Try again in a moment.",
    showOnReset: true,
  },
  [AuthErrorCode.NETWORK_REQUEST_FAILED]: {
    message: "Can't reach the server. Check your connection and try again.",
    showOnReset: true,
  },
  [AuthErrorCode.POPUP_CLOSED_BY_USER]: GOOGLE_CANCELLED,
  [AuthErrorCode.CANCELLED_POPUP_REQUEST]: GOOGLE_CANCELLED,
  [AuthErrorCode.INVALID_ACTION_CODE]: DEAD_LINK,
  [AuthErrorCode.EXPIRED_ACTION_CODE]: DEAD_LINK,
  [AuthErrorCode.USER_TOKEN_EXPIRED]: LOGIN_AGAIN,
  [AuthErrorCode.REQUIRES_RECENT_LOGIN]: LOGIN_AGAIN,
  [AuthErrorCode.USER_DISABLED]: { message: "This account has been disabled. Contact support." },
  [AuthErrorCode.UNKNOWN]: { message: GENERIC_AUTH_MESSAGE },
};

/** Look up a code's presentation; unknown, missing or inherited property names have none. */
function presentationOf(code: string | undefined): AuthPresentation | undefined {
  return code !== undefined && Object.hasOwn(AUTH_ERRORS, code) ? AUTH_ERRORS[code as AuthErrorCode] : undefined;
}

/** Read a string code from an object-shaped exception and leave unknown errors unclassified. */
export function errorCode(err: unknown): string | undefined {
  if (err && typeof err === "object" && "code" in err && typeof (err as { code: unknown }).code === "string") {
    return (err as { code: string }).code;
  }
  return undefined;
}

/** Simple shape check (something@host.tld); the server stays the authority. */
export const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Translate provider codes into safe form messages, with field hints or a login link when appropriate. */
export function mapAuthError(code: string | undefined): MappedAuthError {
  const p = presentationOf(code);
  if (!p) return { message: GENERIC_AUTH_MESSAGE };
  const { message, offerLogin, field } = p;
  return { message, ...(offerLogin ? { offerLogin } : {}), ...(field ? { field } : {}) };
}

/** The user closed the Google popup (or a second click replaced it): not an error worth showing. */
export function isPopupCancel(err: unknown): boolean {
  return presentationOf(errorCode(err))?.popupCancel === true;
}

/** Whether a Google popup failure should fall back to a redirect sign-in. */
export function isPopupFallback(err: unknown): boolean {
  return presentationOf(errorCode(err))?.popupFallback === true;
}

/** Firebase action-code failures that mean the link itself is dead (not a transient error). */
export function isExpiredCode(err: unknown): boolean {
  return presentationOf(errorCode(err))?.deadLink === true;
}

/** Whether the credentials did not match an account (wrong password, or no such credential). */
export function isBadCredential(err: unknown): boolean {
  return presentationOf(errorCode(err))?.badCredential === true;
}

/** Reset-password form: whether this failure says nothing about the account, so it may be shown. */
export function isShownOnReset(err: unknown): boolean {
  return presentationOf(errorCode(err))?.showOnReset === true;
}
