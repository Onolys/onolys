import { matchPath, parsePath } from "react-router";
import { ROUTES } from "../../constants";

const routePatterns = Object.values(ROUTES)
  .filter((path) => path !== ROUTES.home && path !== ROUTES.notFound)
  .sort((first, second) => Number(first.includes(":")) - Number(second.includes(":")));

const allowedQueryKeys = new Set([
  "utm_source",
  "utm_medium",
  "utm_campaign",
  "utm_term",
  "utm_content",
  "utm_id",
  "ref",
]);

/** Return a fixed route pattern so analytics never receives path IDs or a raw unknown URL. */
export function routeTemplate(pathname: string): string {
  const { pathname: path = "" } = parsePath(pathname);
  return routePatterns.find((pattern) => matchPath({ path: pattern, end: true }, path)) ?? "/not-found";
}

/** Retain only campaign parameters, including the leading question mark when any remain. */
export function allowedQuery(search: string): string {
  const allowed = new URLSearchParams();
  for (const [key, value] of new URLSearchParams(search)) {
    if (allowedQueryKeys.has(key)) allowed.append(key, value);
  }
  const query = allowed.toString();
  return query ? `?${query}` : "";
}
