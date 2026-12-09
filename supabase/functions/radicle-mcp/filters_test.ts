// deno test supabase/functions/radicle-mcp/filters_test.ts
import assert from "node:assert/strict";
import { describe, fold, FOLD_FROM, FOLD_TO, funderPatterns, hasFilter, institutionRegex, names, parseFilters } from "./filters.ts";

// The regex as Postgres reads it, approximated in JavaScript (\m and \M are word starts and ends).
const pg = (re: string) => new RegExp(re.replace(/\\m/g, "\\b").replace(/\\M/g, "\\b"));

Deno.test("fold removes accents, case and punctuation", () => {
  assert.equal(fold("Universität Zürich"), "universitat zurich");
  assert.equal(fold("BFH-HAFL"), "bfh hafl");
  assert.equal(fold("École polytechnique fédérale"), "ecole polytechnique federale");
});

Deno.test("the SQL fold maps letter for letter", () => assert.equal([...FOLD_FROM].length, [...FOLD_TO].length));

Deno.test("names accepts a string, a comma list or an array", () => {
  assert.deepEqual(names("Innosuisse"), ["Innosuisse"]);
  assert.deepEqual(names("SNF, BLW; BAFU"), ["SNF", "BLW", "BAFU"]);
  assert.deepEqual(names(["ETH", " ETH ", "x"]), ["ETH"]);
  assert.deepEqual(names(undefined), []);
  assert.equal(names(["a1", "b2", "c3", "d4", "e5", "f6"]).length, 5);
});

Deno.test("funder aliases map to the spellings in the data", () => {
  assert.deepEqual(funderPatterns(["BLW"]), ["FOAG"]);
  assert.deepEqual(funderPatterns(["Bundesamt für Landwirtschaft"]), ["FOAG"]);
  assert.deepEqual(funderPatterns(["KTI"]), ["INNOSUISSE"]);
  assert.deepEqual(funderPatterns(["Schweizerischer Nationalfonds"]), ["SNF%"]);
  assert.deepEqual(funderPatterns(["OSAV"]), ["BLV"]);
  assert.ok(funderPatterns(["Agroscope"]).includes("ACW%"));
  assert.deepEqual(funderPatterns(["Gebert Rüf_50%"]), ["%Gebert Rüf\\_50\\%%"]); // unknown: escaped substring
});

Deno.test("institution matches whole words and known names", () => {
  const eth = pg(institutionRegex(["ETH"])!);
  assert.ok(eth.test(fold("ETH Zurich")));
  assert.ok(eth.test(fold("Institut für Lebensmittelwissenschaften ETH Zürich")));
  assert.ok(!eth.test(fold("Elisabeth Meier")));
  assert.ok(!eth.test(fold("new methods")));
  const uzh = pg(institutionRegex(["UZH"])!);
  assert.ok(uzh.test(fold("Universität Zürich")) && uzh.test(fold("University of Zurich")));
  const hafl = pg(institutionRegex(["BFH-HAFL"])!);
  assert.ok(hafl.test(fold("Berner Fachhochschule HAFL")) && hafl.test(fold("Berne University of Applied Sciences")));
  const firm = pg(institutionRegex(["Planted Foods"])!);
  assert.ok(firm.test(fold("Planted Foods AG")) && !firm.test(fold("Planted")));
  assert.equal(institutionRegex([]), null);
  assert.ok(!pg(institutionRegex(["a.b"])!).test("axb"));     // regex characters are escaped
});

Deno.test("parseFilters: years, budget, sort and paging", () => {
  const f = parseFilters({ year_from: 2024, year_to: "2018", budget_min_chf: "1'000'000", budget_max_chf: 50000,
                           sort: "budget", offset: 9999 }, false);
  assert.equal(f.yearFrom, 2018); assert.equal(f.yearTo, 2024);       // swapped into order
  assert.equal(f.budgetMin, 50000); assert.equal(f.budgetMax, 1000000);
  assert.equal(f.sort, "budget"); assert.equal(f.offset, 500);
  assert.ok(hasFilter(f));
  assert.equal(parseFilters({ year_from: 12 }, true).yearFrom, null);  // nonsense years are ignored
  assert.equal(parseFilters({}, true).sort, "relevance");
  assert.equal(parseFilters({ sort: "relevance" }, false).sort, "newest"); // nothing to rank without words
  assert.ok(!hasFilter(parseFilters({ sort: "newest" }, false)));
  assert.deepEqual(describe(parseFilters({ funder: "BLW", running_in: 2022 }, false)),
                   { funder: ["BLW"], running_in: 2022, sort: "newest" });
});
