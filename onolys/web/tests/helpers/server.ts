import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { me } from "./api";

/** Stateless network edge: each test installs only the responses it needs. Only `/me` has a default (every flag on), since every signed-in page waits for it. The path matches any origin so no `window` is read at import (node-environment tests load this file too). */
export const server = setupServer(http.get("*/me", () => HttpResponse.json(me())));
