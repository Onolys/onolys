// @vitest-environment node
import { resolve } from "node:path";
import { loadConfigFromFile } from "vite";
import { afterEach, describe, expect, it, vi } from "vitest";

const configPath = resolve(import.meta.dirname, "../vite.config.ts");
const buildConfig = (mode = "production") =>
  loadConfigFromFile({ command: "build", mode }, configPath, undefined, "silent");

afterEach(() => vi.unstubAllEnvs());

describe("public contact in web builds", () => {
  it.each([undefined, "", "   ", "invalid", "support@example.test", "contact@example.com?subject=hello"])(
    "rejects %j in deploy mode",
    async (address) => {
      vi.stubEnv("VITE_CONTACT_EMAIL", address);
      await expect(buildConfig()).rejects.toThrow("VITE_CONTACT_EMAIL must be set to a public support email address");
    },
  );

  it("accepts a configured public address in deploy mode", async () => {
    vi.stubEnv("VITE_CONTACT_EMAIL", "support+web@example.com");
    await expect(buildConfig()).resolves.toMatchObject({
      config: { define: { "import.meta.env.VITE_CONTACT_EMAIL": '"support+web@example.com"' } },
    });
  });

  it.each(["stack", "test"])("uses the reserved contact configured in %s mode", async (mode) => {
    vi.stubEnv("VITE_CONTACT_EMAIL", undefined);
    await expect(buildConfig(mode)).resolves.toMatchObject({
      config: { define: { "import.meta.env.VITE_CONTACT_EMAIL": '"support@example.test"' } },
    });
  });
});
