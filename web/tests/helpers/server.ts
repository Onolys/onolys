import { setupServer } from "msw/node";

/** Stateless network edge: each test installs only the responses it needs. */
export const server = setupServer();
