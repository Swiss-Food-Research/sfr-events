// Return addresses of the usual AI apps: their web hosts, a local port (desktop clients) or an app scheme.
// Any other https address still works, but the person has to type its host on the consent page first
// (security review of 21 December 2026: a link from someone else must not hand over a token with one click).
const KNOWN_HOSTS = /(^|\.)(claude\.ai|claude\.com|anthropic\.com|chatgpt\.com|openai\.com|mistral\.ai)$/i;
export function knownReturn(u: string): boolean {
  try {
    const x = new URL(u);
    const h = x.hostname.replace(/^\[|\]$/g, "");
    if (x.protocol === "https:") return KNOWN_HOSTS.test(h);
    if (x.protocol === "http:") return /^(localhost|127\.0\.0\.1|::1)$/.test(h);
    return true;   // app scheme such as cursor:// or vscode://, registered on the person's own computer
  } catch { return false; }
}
