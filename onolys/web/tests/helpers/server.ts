import { setupServer } from "msw/node";
import { me, respond } from "./api";

/** Stateless network edge: each test installs only the responses it needs. Only `/me` has a default (every flag on), since every signed-in page waits for it. */
export const server = setupServer(respond.me(me()));
