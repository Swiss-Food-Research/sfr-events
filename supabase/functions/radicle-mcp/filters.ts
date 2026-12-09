// Project filters for radicle_search: funder, institution, start year, running year and budget.
// Pure functions only (no database), so filters_test.ts can check them with `deno test`.
//
// What the copied columns hold, by source (see sync/knowledge.py):
//   aramis       funder = federal office (INNOSUISSE, FOAG, BLV, BAFU, BAG, SECO, Agroscope stations ACW/ART/ALP);
//                institution, lead and partners are free text and often empty.
//   snf          funder = the host institute, not the funder; lead = university; institution = applicant (a person).
//   regiosuisse  funder = "regiosuisse / SECO"; institution = the project's organisation.
// The search therefore treats every SNF project as funded by SNF and reads the host institute as an institution.

export type Sort = "relevance" | "newest" | "oldest" | "budget";

export interface Filters {
  funder: string[];            // labels as given, for the reply
  funderRegex: string | null;  // Postgres ARE, matched against the folded effective funder
  institution: string[];
  institutionRegex: string | null; // Postgres ARE, matched against the folded organisation text
  yearFrom: number | null;
  yearTo: number | null;
  runningIn: number | null;
  budgetMin: number | null;
  budgetMax: number | null;
  sort: Sort;
  offset: number;
}

export const SNF_FUNDER = "SNF (Swiss National Science Foundation)";

// Funder names people use, mapped to the spellings in the data (as regex alternatives on folded text).
// ARAMIS stores short codes (FOAG, BLV, INNOSUISSE), ZHAW the full names ("Bundesamt für Umwelt BAFU",
// "Innosuisse Innovationsscheck"), so each alias lists both.
const FUNDER_ALIASES: [RegExp, string[]][] = [
  [/^(snf|snsf|fns|nf|sinergia|swiss national science foundation|schweizerischer nationalfonds|nationalfonds|fonds national suisse)$/,
    ["snf", "snsf", "swiss national science foundation", "schweizerischer nationalfonds", "fonds national suisse"]],
  [/^(innosuisse|kti|cti)$/, ["innosuisse", "kti", "cti", "kommission fur technologie und innovation"]],
  [/^(blw|foag|ofag|uffa|federal office for agriculture|bundesamt fur landwirtschaft|office federal de l agriculture)$/,
    ["foag", "blw", "ofag", "bundesamt fur landwirtschaft", "federal office for agriculture", "office federal de l agriculture"]],
  [/^(blv|fsvo|osav|usav|federal food safety and veterinary office|bundesamt fur lebensmittelsicherheit und veterinarwesen)$/,
    ["blv", "fsvo", "osav", "bundesamt fur lebensmittelsicherheit und veterinarwesen", "federal food safety and veterinary office"]],
  [/^(bafu|foen|ofev|ufam|federal office for the environment|bundesamt fur umwelt)$/,
    ["bafu", "foen", "ofev", "bundesamt fur umwelt", "federal office for the environment"]],
  [/^(bag|foph|ofsp|ufsp|federal office of public health|bundesamt fur gesundheit)$/,
    ["bag", "foph", "ofsp", "bundesamt fur gesundheit", "federal office of public health"]],
  [/^(bfe|sfoe|ofen|federal office of energy|bundesamt fur energie)$/, ["bfe", "sfoe", "ofen", "bundesamt fur energie", "federal office of energy"]],
  [/^(sbfi|seri|sefri|staatssekretariat fur bildung forschung und innovation)$/,
    ["sbfi", "seri", "sefri", "staatssekretariat fur bildung forschung und innovation"]],
  [/^agroscope$/, ["agroscope", "acw", "art", "alp"]],
  [/^(regiosuisse|nrp|npr|nrp regiosuisse|neue regionalpolitik|new regional policy)$/,
    ["regiosuisse", "neue regionalpolitik", "new regional policy"]],
  [/^seco$/, ["seco", "staatssekretariat fur wirtschaft", "state secretariat for economic affairs"]],
  [/^(eu|european union|horizon|horizon europe|horizon 2020|fp7)$/, ["eu", "european union", "horizon europe", "horizon 2020", "fp7"]],
];

// Institution names people use, mapped to the spellings in the data (as regex alternatives on folded text).
const INSTITUTION_ALIASES: [RegExp, string[]][] = [
  [/^(eth|ethz|eth zurich)$/, ["eth", "eidgenossische technische hochschule zurich", "swiss federal institute of technology zurich"]],
  [/^(epfl|eth lausanne)$/, ["epfl", "ecole polytechnique federale de lausanne"]],
  [/^(uzh|university of zurich|universitat zurich|unizh)$/, ["uzh", "university of zurich", "universitat zurich", "universite de zurich"]],
  [/^(unibe|university of bern|universitat bern)$/, ["unibe", "university of bern", "university of berne", "universitat bern", "universite de berne"]],
  [/^(unibas|university of basel|universitat basel)$/, ["unibas", "university of basel", "universitat basel", "universite de bale"]],
  [/^(unil|university of lausanne|universite de lausanne)$/, ["unil", "university of lausanne", "universite de lausanne"]],
  [/^(unige|university of geneva|universite de geneve)$/, ["unige", "university of geneva", "universite de geneve"]],
  [/^(unifr|university of fribourg|universite de fribourg|universitat freiburg)$/,
    ["unifr", "university of fribourg", "universite de fribourg", "universitat freiburg"]],
  [/^(unine|university of neuchatel|universite de neuchatel)$/, ["unine", "university of neuchatel", "universite de neuchatel"]],
  [/^(bfh|hafl|bfh hafl|berner fachhochschule)$/, ["bfh", "hafl", "berner fachhochschule", "bern university of applied sciences", "berne university of applied sciences",
    "hochschule fur agrar forst und lebensmittelwissenschaften"]],
  [/^(zhaw|zurich university of applied sciences)$/, ["zhaw", "zurcher hochschule fur angewandte wissenschaften",
    "zurich university of applied sciences"]],
  [/^(hes so|hesso|hes so valais|hevs)$/, ["hes so", "hevs", "haute ecole specialisee de suisse occidentale"]],
  [/^(fibl|research institute of organic agriculture|forschungsinstitut fur biologischen landbau)$/,
    ["fibl", "research institute of organic agriculture", "forschungsinstitut fur biologischen landbau"]],
  [/^agroscope$/, ["agroscope", "changins", "wadenswil", "reckenholz", "tanikon", "liebefeld", "posieux"]],
  [/^(wsl|swiss federal institute for forest snow and landscape research)$/, ["wsl", "forest snow and landscape"]],
  [/^(eawag)$/, ["eawag"]],
  [/^(empa)$/, ["empa"]],
];

// Lower case, accents removed, anything that is not a letter or digit turned into one space.
// The SQL side folds the organisation text the same way (FOLD_FROM / FOLD_TO below).
export function fold(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}
export const FOLD_FROM = "ÄÖÜäöüÉÈÊËéèêëÀÂÁàâáÎÏÍîïíÔÓôóÛÙÚûùúÇçÑñ";
export const FOLD_TO = "AOUaouEEEEeeeeAAAaaaIIIiiiOOooUUUuuuCcNn";

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

// One name or several (array, or separated by commas or semicolons), at most five, each at most 80 characters.
export function names(v: unknown): string[] {
  const list = Array.isArray(v) ? v.map(String) : typeof v === "string" ? v.split(/[,;]/) : [];
  return [...new Set(list.map((s) => s.trim().slice(0, 80)).filter((s) => fold(s).length >= 2))].slice(0, 5);
}

// Whole-word match on folded text: known names expand to their spellings in the data,
// anything else matches as a phrase ("Mercator" finds "Stiftung Mercator Schweiz").
function wordRegex(list: string[], aliases: [RegExp, string[]][]): string | null {
  const alts: string[] = [];
  for (const name of list) {
    const f = fold(name);
    if (!f) continue;
    const alias = aliases.find(([re]) => re.test(f));
    alts.push(...(alias ? alias[1] : [f]));
  }
  if (!alts.length) return null;
  const parts = [...new Set(alts)].map((a) => a.split(" ").map(escapeRe).join(" +"));
  return `\\m(${parts.join("|")})\\M`;
}

export function funderRegex(list: string[]): string | null {
  return wordRegex(list, FUNDER_ALIASES);
}

// Whole-word match, so "ETH" does not hit "Elisabeth" or "methods".
export function institutionRegex(list: string[]): string | null {
  return wordRegex(list, INSTITUTION_ALIASES);
}

const year = (v: unknown): number | null => {
  if (v === null || v === undefined || v === "") return null;
  const n = Math.round(Number(v));
  return Number.isFinite(n) && n >= 1900 && n <= 2100 ? n : null;
};
const chf = (v: unknown): number | null => {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(String(v).replace(/['’\s]/g, ""));
  return Number.isFinite(n) && n >= 0 ? n : null;
};

export function parseFilters(a: Record<string, unknown>, hasQuery: boolean): Filters {
  const funder = names(a.funder), institution = names(a.institution);
  let yearFrom = year(a.year_from), yearTo = year(a.year_to);
  if (yearFrom !== null && yearTo !== null && yearFrom > yearTo) [yearFrom, yearTo] = [yearTo, yearFrom];
  let budgetMin = chf(a.budget_min_chf), budgetMax = chf(a.budget_max_chf);
  if (budgetMin !== null && budgetMax !== null && budgetMin > budgetMax) [budgetMin, budgetMax] = [budgetMax, budgetMin];
  const s = String(a.sort ?? "").toLowerCase();
  let sort: Sort = (["relevance", "newest", "oldest", "budget"] as const).find((x) => x === s) ?? (hasQuery ? "relevance" : "newest");
  if (sort === "relevance" && !hasQuery) sort = "newest";
  const off = Math.round(Number(a.offset ?? 0));
  return {
    funder, funderRegex: funderRegex(funder),
    institution, institutionRegex: institutionRegex(institution),
    yearFrom, yearTo, runningIn: year(a.running_in),
    budgetMin, budgetMax, sort,
    offset: Number.isFinite(off) ? Math.min(500, Math.max(0, off)) : 0,
  };
}

export function hasFilter(f: Filters): boolean {
  return f.funderRegex !== null || f.institutionRegex !== null || f.yearFrom !== null || f.yearTo !== null ||
    f.runningIn !== null || f.budgetMin !== null || f.budgetMax !== null;
}

// What the reply echoes back, so the AI can say which filters were applied.
export function describe(f: Filters): Record<string, unknown> {
  const d: Record<string, unknown> = {};
  if (f.funder.length) d.funder = f.funder;
  if (f.institution.length) d.institution = f.institution;
  if (f.yearFrom !== null) d.year_from = f.yearFrom;
  if (f.yearTo !== null) d.year_to = f.yearTo;
  if (f.runningIn !== null) d.running_in = f.runningIn;
  if (f.budgetMin !== null) d.budget_min_chf = f.budgetMin;
  if (f.budgetMax !== null) d.budget_max_chf = f.budgetMax;
  d.sort = f.sort;
  if (f.offset) d.offset = f.offset;
  return d;
}
