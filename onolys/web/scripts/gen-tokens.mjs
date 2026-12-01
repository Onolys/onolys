import { writeFile } from "node:fs/promises";
import { renderTokensCss } from "../src/design-system/tokens/tokens.ts";

await writeFile(new URL("../src/design-system/tokens/tokens.css", import.meta.url), renderTokensCss());
