// Pulse connector: shaping and filtering the stories that pulse.hub_stories serves to the Pulse tab.
// Pure functions, no database, so they can be tested with `deno test` (stories_test.ts).

export type Source = { name: string; title: string; url: string; at: string };
export type Story = {
  id: string; rel: number; score: number; added: string; title: string; url: string; lang: string; source: string;
  summary: string; scope: string; igs: string[]; sources: Source[]; votes: number; mine?: boolean;
};

// Innovation Groups as the Pulse tab names them (web/static/pulse.js, IG).
export const IGS: Record<string, string> = {
  zgl: "Future Proof Farming",
  digitalization: "Digitalization",
  proteins4future: "Proteins4Future",
  verpackung: "Packaging",
  aquakultur: "Aquaculture",
  bioconversion: "Bioconversion",
  nonthermalpreservation: "Non-Thermal Preservation",
  sustainablenutrition: "Sustainable Nutrition",
  "getreide-backwaren": "Grains & Baked Goods",
  insekten: "Insects",
  pilze: "Fungi & Fungal Systems",
  schokolade: "Cocoa & Chocolate",
  kaffee: "Coffee",
};
// Other names people use for the groups (German names, abbreviations).
const ALIASES: Record<string, string> = {
  farming: "zgl", "future proof farming": "zgl", "zukunftsgerichtete landwirtschaft": "zgl", landwirtschaft: "zgl",
  digi: "digitalization", digitalisierung: "digitalization", digitalisation: "digitalization",
  p4f: "proteins4future", proteins: "proteins4future", protein: "proteins4future",
  packaging: "verpackung", aquaculture: "aquakultur", insects: "insekten", fungi: "pilze", mushrooms: "pilze",
  ntp: "nonthermalpreservation", "non thermal preservation": "nonthermalpreservation",
  sunu: "sustainablenutrition", nutrition: "sustainablenutrition",
  chocolate: "schokolade", cocoa: "schokolade", "ak schoko": "schokolade", coffee: "kaffee",
  grains: "getreide-backwaren", "getreide backwaren": "getreide-backwaren", bakery: "getreide-backwaren",
  "fungal systems": "pilze",
};
const fold = (s: string) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9& ]+/g, " ")
  .replace(/\s+/g, " ").trim();

/** Innovation Group key for a name, key or alias; null when unknown, "" when none was given. */
export function igKey(v: unknown): string | null {
  const s = fold(String(v ?? ""));
  if (!s) return "";
  if (IGS[s.replace(/ /g, "")]) return s.replace(/ /g, "");
  if (ALIASES[s]) return ALIASES[s];
  for (const [k, name] of Object.entries(IGS)) if (fold(name) === s) return k;
  return null;
}

export const SCOPES = ["swiss", "europe", "global"];

const STOP = new Set(("the and for are with was were this that from into over under our your their its has have had " +
  "can will not all any per via und der die das ein eine auf aus bei mit von zur zum les des une dans pour sur avec " +
  "news story stories latest new").split(" "));

/** Search terms: words of three letters or more, without stop words, folded (accents off, lower case). */
export function terms(q: string): string[] {
  const seen = new Set<string>();
  for (const t of fold(q).split(" ")) if (t.length >= 3 && !STOP.has(t)) seen.add(t);
  return [...seen].slice(0, 12);
}

/** Search score: how many terms appear in title, summary, source and report titles; title hits count double. */
export function match(s: Story, ts: string[]): number {
  if (!ts.length) return 0;
  const title = fold(s.title ?? "");
  const rest = fold([s.summary, s.source, ...(s.sources ?? []).map((x) => `${x.name} ${x.title}`),
    ...(s.igs ?? []).map((g) => IGS[g] ?? g)].join(" "));
  let n = 0;
  for (const t of ts) {
    if (title.includes(t)) n += 2;
    else if (rest.includes(t)) n += 1;
  }
  return n;
}

export type Filter = { ig?: string; scope?: string; since?: number };
export function keep(s: Story, f: Filter): boolean {
  if (f.ig && !(s.igs ?? []).includes(f.ig)) return false;
  if (f.scope && s.scope !== f.scope) return false;
  if (f.since && Date.parse(s.added) < f.since) return false;
  return true;
}

/** A story as the connector returns it in lists: no vote flags, readable group names, rating 1-5 and score 0-100. */
export function brief(s: Story) {
  return {
    id: s.id, title: s.title, summary: s.summary, url: s.url, source: s.source, language: s.lang,
    published: s.added?.slice(0, 10), scope: s.scope, rating: s.rel, score: s.score,
    innovation_groups: (s.igs ?? []).filter((g) => IGS[g]).map((g) => IGS[g]),
    reports: (s.sources ?? []).length, useful_votes: s.votes ?? 0,
  };
}

/** One story with every report on it. */
export function full(s: Story, hub: string) {
  return {
    ...brief(s),
    reports: (s.sources ?? []).map((x) => ({ source: x.name, title: x.title, url: x.url, published: x.at?.slice(0, 10) })),
    hub_url: `${hub}/pulse/?s=${s.id}`,
  };
}

/** What is moving, by Innovation Group: count of stories per group and the best few of each. */
export function byIg(list: Story[], perIg: number) {
  return Object.entries(IGS).map(([k, name]) => {
    const mine = list.filter((s) => (s.igs ?? []).includes(k));
    return { innovation_group: name, key: k, stories: mine.length, top: mine.slice(0, perIg).map(brief) };
  }).sort((a, b) => b.stories - a.stories);
}
