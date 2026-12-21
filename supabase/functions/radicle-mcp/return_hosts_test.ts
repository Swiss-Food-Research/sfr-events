// deno test supabase/functions/radicle-mcp/return_hosts_test.ts (pulse-mcp has an identical copy of return_hosts.ts)
import { assertEquals } from "jsr:@std/assert@1";
import { knownReturn } from "./return_hosts.ts";
import { knownReturn as pulseKnown } from "../pulse-mcp/return_hosts.ts";

Deno.test("the usual AI apps return without a typed confirmation", () => {
  for (const u of ["https://claude.ai/api/mcp/auth_callback", "https://chatgpt.com/connector_platform_oauth_redirect",
    "https://chat.mistral.ai/cb", "http://localhost:6274/oauth/callback", "http://127.0.0.1:33418/", "http://[::1]:8080/cb",
    "cursor://anysphere.cursor-retrieval/oauth/callback", "vscode://vscode.github-authentication/did-authenticate"]) {
    assertEquals(knownReturn(u), true, u);
    assertEquals(pulseKnown(u), true, u);
  }
});

Deno.test("other hosts and look-alikes need the typed confirmation", () => {
  for (const u of ["https://evil.example/cb", "https://claude.ai.evil.example/cb", "https://notclaude.ai/cb",
    "http://claude.ai/cb", "http://localhost.evil.example/cb", "not a url"]) {
    assertEquals(knownReturn(u), false, u);
    assertEquals(pulseKnown(u), false, u);
  }
});
