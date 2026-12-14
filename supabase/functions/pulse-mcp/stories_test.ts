// deno test supabase/functions/pulse-mcp/stories_test.ts
import { assertEquals } from "jsr:@std/assert@1";
import { brief, byIg, full, igKey, keep, match, type Story, terms } from "./stories.ts";

const s = (o: Partial<Story>): Story => ({
  id: "abc", rel: 4, score: 70, added: "2026-12-10T08:00:00+00:00", title: "Bühler opens protein plant", url: "https://x.ch/a",
  lang: "de", source: "foodaktuell", summary: "A new extrusion line for pea protein in Uzwil.", scope: "swiss",
  igs: ["proteins4future"], sources: [{ name: "foodaktuell", title: "Bühler eröffnet", url: "https://x.ch/a", at: "2026-12-10" }],
  votes: 2, mine: true, ...o,
});

Deno.test("igKey takes keys, names and aliases", () => {
  assertEquals(igKey("zgl"), "zgl");
  assertEquals(igKey("Future Proof Farming"), "zgl");
  assertEquals(igKey("P4F"), "proteins4future");
  assertEquals(igKey("Verpackung"), "verpackung");
  assertEquals(igKey("packaging"), "verpackung");
  assertEquals(igKey("Non-Thermal Preservation"), "nonthermalpreservation");
  assertEquals(igKey("Fungi & Fungal Systems"), "pilze");
  assertEquals(igKey(""), "");
  assertEquals(igKey(undefined), "");
  assertEquals(igKey("astrophysics"), null);
});

Deno.test("terms drop short and stop words and fold accents", () => {
  assertEquals(terms("The new Bühler pea-protein news"), ["buhler", "pea", "protein"]);
  assertEquals(terms("a of"), []);
});

Deno.test("match ranks title hits above summary hits", () => {
  assertEquals(match(s({}), terms("Bühler")), 2);
  assertEquals(match(s({}), terms("Uzwil")), 1);
  assertEquals(match(s({}), terms("Bühler Uzwil cocoa")), 3);
  assertEquals(match(s({}), terms("cocoa")), 0);
  assertEquals(match(s({}), terms("Proteins4Future")), 1);   // group name counts
});

Deno.test("keep filters by group, scope and date", () => {
  assertEquals(keep(s({}), { ig: "proteins4future" }), true);
  assertEquals(keep(s({}), { ig: "kaffee" }), false);
  assertEquals(keep(s({}), { scope: "europe" }), false);
  assertEquals(keep(s({}), { since: Date.parse("2026-12-11") }), false);
  assertEquals(keep(s({}), {}), true);
});

Deno.test("brief hides the vote flag and names groups", () => {
  const b = brief(s({ igs: ["proteins4future", "unknown"] }));
  assertEquals(b.innovation_groups, ["Proteins4Future"]);
  assertEquals("mine" in b, false);
  assertEquals(b.published, "2026-12-10");
  assertEquals(b.reports, 1);
});

Deno.test("full lists reports and links the hub", () => {
  const f = full(s({}), "https://hub.example");
  assertEquals(f.hub_url, "https://hub.example/pulse/?s=abc");
  assertEquals(f.reports[0].source, "foodaktuell");
});

Deno.test("byIg counts and sorts groups", () => {
  const out = byIg([s({}), s({ id: "b", igs: ["kaffee", "proteins4future"] })], 1);
  assertEquals(out[0].key, "proteins4future");
  assertEquals(out[0].stories, 2);
  assertEquals(out[0].top.length, 1);
  assertEquals(out.find((x) => x.key === "kaffee")!.stories, 1);
});
