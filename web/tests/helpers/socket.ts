import { ws } from "msw";

/** Register the returned link's connection handler with the shared test server. */
export const socket = ws.link;
