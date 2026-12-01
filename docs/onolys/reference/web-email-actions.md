# Email action links

**Audience:** web contributors and maintainers.

An email action opens the public `/auth/action` page. For verification, the recipient clicks the verify button before the one-time code is applied. Password reset validates the code before offering a new-password form.

| Mode | What the recipient does |
| --- | --- |
| `verifyEmail` | Confirm verification. If signed in, the app refreshes the current account and token. |
| `resetPassword` | Enter a new password. |
| `verifyAndChangeEmail` | Confirm the new address shown by the app. |
| `recoverEmail` | Confirm the address to restore. The app offers a password-reset email afterward. |

The page handles expired or invalid codes and restricts continuation links to its origin or known HTTPS app hosts. [Action page](../../../onolys/web/src/design-system/auth/pages/AuthAction.tsx) · [Allowed app hosts](../../../onolys/web/src/config.ts)

The API sends verification email and schedules password-reset email through its email service. A fallback send uses the same delivery key as queue retries. Change-email and recovery actions use the Identity Platform callback URL. [Email service](../../../onolys/api/src/onolys_api/email/service.py) · [Identity Platform configuration](../../../onolys/infra/scripts/identity-config.py)
