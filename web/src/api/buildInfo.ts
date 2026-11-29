/**
 * Web build id, sent as `X-Client-Version` on every API request. `VITE_BUILD_SHA` is set by
 * the build (vite.config.ts fills it from `GITHUB_SHA` in CI); `dev` locally.
 */
import { buildVersion } from "../config";

export const WEB_VERSION: string = buildVersion();
