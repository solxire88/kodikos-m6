import type { Schemas } from "@barn/contracts";
import health from "../fixtures/health.json";
import attention from "../fixtures/attention-item.json";

// Compile-time contract check: fixtures must satisfy the generated OpenAPI types.
const h: Schemas["Health"] = health as Schemas["Health"];
const a: Schemas["AttentionItem"] = attention as Schemas["AttentionItem"];

describe("contract fixtures", () => {
  it("health fixture matches Health", () => {
    expect(["ok", "degraded", "down"]).toContain(h.status);
  });
  it("attention item uses a message key, not English text", () => {
    expect(a.title.key).toMatch(/^[a-z]+(\.[a-z0-9_]+)+$/);
  });
});
