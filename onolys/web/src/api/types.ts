/**
 * Thin aliases over the GENERATED contract types (`schema.d.ts` from
 * `api/openapi.json`, `report.d.ts` from `report.schema.json`). Nothing here
 * restates a shape: every name is derived, so `npm run gen:api` stays the only
 * source of truth.
 */
import type { components, paths } from "./schema";

export type { Report } from "./report";

export type Schemas = components["schemas"];
export type UploadLimits = Schemas["UploadLimits"];
export type SessionState = Schemas["SessionRef"]["status"];
export type ErrorCode = Schemas["ErrorDetailModel"]["code"];

type StripV1<P> = P extends `/v1${infer R}` ? R : P;
/**
 * The generated `paths` keys carry the `/v1` prefix; the client's base URL is
 * already `/v1`, so call sites use the unprefixed path.
 */
export type ApiPaths = { [K in keyof paths as StripV1<K>]: paths[K] };

/** The stored rating card is an opaque object in OpenAPI; the change goal is the only field the web reads or writes. */
export type RatingCard = { change_goal?: string | null };
