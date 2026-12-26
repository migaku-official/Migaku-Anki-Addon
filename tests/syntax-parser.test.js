/**
 * Unit tests for syntax parsing across different languages
 * Run with: node tests/syntax-parser.test.js
 */

const { readFileSync } = require("fs");
const { join } = require("path");

// Test utilities
function assertEquals(actual, expected, message) {
  const actualStr = JSON.stringify(actual);
  const expectedStr = JSON.stringify(expected);
  if (actualStr !== expectedStr) {
    throw new Error(
      `${message}\nExpected: ${expectedStr}\nActual: ${actualStr}`,
    );
  }
}

function runTest(name, fn) {
  try {
    fn();
    console.log(`✓ ${name}`);
    return true;
  } catch (error) {
    console.error(`✗ ${name}`);
    console.error(`  ${error.message}`);
    return false;
  }
}

// The parser as a card runs it, out of the language's own card script
function shippedParser(language) {
  const path = join(__dirname, "..", "src", "languages", language, "card", "support.html");
  const parser = readFileSync(path, "utf8").match(/^( *)function parseSyntax\(text\) \{\n.*?^\1\}$/ms);
  if (!parser) throw new Error(`No parseSyntax in ${path}`);
  return new Function(`${parser[0]}\nreturn parseSyntax`)();
}

const parsers = Object.fromEntries(
  ["de", "en", "es", "fr", "it", "pt", "vi"].map((language) => [language, shippedParser(language)]),
);

let passed = 0;
let failed = 0;

// Italian tests
console.log("=== Italian / European Language Tests ===");

if (
  runTest("Italian: New format with parentheses and pipe alternatives", () => {
    const input =
      "(Ho)[avere,verb,m|havere,verb,m] (salutato)[salutare,verb,m]";
    const result = parsers.it(input);

    assertEquals(result.length, 3, "Should parse into 3 elements");
    assertEquals(result[0].type, "syntax", "First element should be syntax");
    assertEquals(result[0].text, "Ho", "Should extract word from parentheses");
    assertEquals(result[0].dict_form, "avere", "Should use first alternative");
    assertEquals(result[0].word_pos, "verb", "Should extract POS");
    assertEquals(result[0].gender, "m", "Should extract gender");

    assertEquals(result[1].type, "plain", "Should have space between words");
    assertEquals(result[1].text, " ", "Should preserve space");

    assertEquals(result[2].text, "salutato", "Should extract second word");
  })
)
  passed++;
else failed++;

if (
  runTest("Italian: Old format without parentheses", () => {
    const input = "Ho[avere,verb,m] salutato[salutare,verb,m]";
    const result = parsers.it(input);

    assertEquals(result.length, 3, "Should parse into 3 elements");
    assertEquals(
      result[0].text,
      "Ho",
      "Should extract word without parentheses",
    );
    assertEquals(result[0].dict_form, "avere", "Should extract lemma");
  })
)
  passed++;
else failed++;

if (
  runTest("Italian: Contractions with apostrophes", () => {
    const input = "(d')[di,adp]acqua";
    const result = parsers.it(input);

    assertEquals(result.length, 2, "Should parse into 2 elements");
    assertEquals(
      result[0].text,
      "d'",
      "Should handle apostrophe in contraction",
    );
    assertEquals(result[0].dict_form, "di", "Should extract preposition");
    assertEquals(result[0].word_pos, "adp", "Should identify as adposition");
    assertEquals(result[1].text, "acqua", "Should handle plain text after");
  })
)
  passed++;
else failed++;

if (
  runTest("Italian: Complex sentence with multiple forms", () => {
    const input =
      "(il)[il,art,m] (mio)[mio,det,m|mio,pron,m] (amico)[amico,noun,m|amico,adj,m|amicare,verb]";
    const result = parsers.it(input);

    assertEquals(result[0].text, "il", "Should parse article");
    assertEquals(result[2].text, "mio", "Should parse determiner");
    assertEquals(
      result[2].dict_form,
      "mio",
      "Should use first alternative for mio",
    );
    assertEquals(result[2].word_pos, "det", "Should use first POS");
    assertEquals(result[4].text, "amico", "Should parse noun");
    assertEquals(
      result[4].word_pos,
      "noun",
      "Should prefer noun over adjective/verb",
    );
  })
)
  passed++;
else failed++;

if (
  runTest("Italian: Mixed old and new format", () => {
    const input =
      "(Ho)[avere,verb] mangiato[mangiare,verb] (la)[il,art,f] pasta";
    const result = parsers.it(input);

    assertEquals(result[0].text, "Ho", "Should parse new format");
    assertEquals(result[2].text, "mangiato", "Should parse old format");
    assertEquals(result[4].text, "la", "Should parse new format again");
    assertEquals(result[5].text, " pasta", "Should have plain text");
  })
)
  passed++;
else failed++;

if (
  runTest("Italian: Plain text without syntax", () => {
    const input = "Ciao mondo";
    const result = parsers.it(input);

    assertEquals(result.length, 1, "Should have single plain element");
    assertEquals(result[0].type, "plain", "Should be plain text");
    assertEquals(result[0].text, "Ciao mondo", "Should preserve text");
  })
)
  passed++;
else failed++;

// French tests
console.log("\n=== French Tests ===");

if (
  runTest("French: Contractions with apostrophes", () => {
    const input = "(l')[le,art,m]eau";
    const result = parsers.fr(input);

    assertEquals(result[0].text, "l'", "Should handle French elision");
    assertEquals(result[0].dict_form, "le", "Should extract article");
  })
)
  passed++;
else failed++;

if (
  runTest("French: Gender markers", () => {
    const input =
      "(le)[le,art,m] (chat)[chat,noun,m] (et)[et,conj] (la)[le,art,f] (maison)[maison,noun,f]";
    const result = parsers.fr(input);

    assertEquals(result[0].gender, "m", "Should mark masculine article");
    assertEquals(result[6].gender, "f", "Should mark feminine article");
  })
)
  passed++;
else failed++;

// English tests
console.log("\n=== English Tests ===");

if (
  runTest("English: With IPA pronunciation", () => {
    const input = "(hello)[hello,intj,həˈloʊ] (world)[world,noun,wɜːld]";
    const result = parsers.en(input);

    assertEquals(result[0].text, "hello", "Should extract word");
    assertEquals(result[0].ipa, ["həˈloʊ"], "Should extract IPA");
    assertEquals(result[2].ipa, ["wɜːld"], "Should extract second IPA");
  })
)
  passed++;
else failed++;

if (
  runTest("English: Multiple IPA alternatives", () => {
    const input = "(either)[either,det,ˈiːðə;ˈaɪðə]";
    const result = parsers.en(input);

    assertEquals(result[0].ipa.length, 2, "Should have two IPA variants");
    assertEquals(result[0].ipa[0], "ˈiːðə", "First pronunciation");
    assertEquals(result[0].ipa[1], "ˈaɪðə", "Second pronunciation");
  })
)
  passed++;
else failed++;

if (
  runTest("English: Old format backward compatibility", () => {
    const input = "I[I,pron] am[be,verb]";
    const result = parsers.en(input);

    assertEquals(result[0].text, "I", "Should parse old format");
    assertEquals(result[0].dict_form, "I", "Should extract pronoun");
    assertEquals(result[2].text, "am", "Should parse verb");
    assertEquals(result[2].dict_form, "be", "Should get infinitive");
  })
)
  passed++;
else failed++;

// Every language that writes (word)[metadata]
console.log("\n=== Words In Every Language ===");

// [syntax, the words it marks, the text the card shows]
const wordCases = [
  ["(xin chào)[xin chào,intj] (tôi)[tôi,pron]", ["xin chào", "tôi"], "xin chào tôi"],
  ["(cảm ơn)[cảm ơn,verb], (được)[được,verb|được,aux]!", ["cảm ơn", "được"], "cảm ơn, được!"],
  ["(d'água)[água,noun,f] (aujourd’hui)[aujourd’hui,adv]", ["d'água", "aujourd’hui"], "d'água aujourd’hui"],
  ["(well-known)[well-known,adj]", ["well-known"], "well-known"],
  ["được[được,verb] cafe\u0301[café,noun]", ["được", "cafe\u0301"], "được cafe\u0301"],
  ["(one (two)[two,num] three)", ["two"], "(one two three)"],
  ["(see below) and 漢字[かんじ] stay", [], "(see below) and 漢字[かんじ] stay"],
];

for (const [language, parse] of Object.entries(parsers)) {
  for (const [input, words, shown] of wordCases) {
    if (
      runTest(`${language}: ${input}`, () => {
        const result = parse(input);
        const marked = result.filter(({ type }) => type === "syntax");
        assertEquals(marked.map(({ text }) => text), words, "Should mark these words");
        assertEquals(result.map(({ text }) => text).join(""), shown, "Should show this text");
      })
    )
      passed++;
    else failed++;
  }
}

// Edge cases
console.log("\n=== Edge Cases ===");

if (
  runTest("Empty metadata", () => {
    const input = "(word)[]";
    const result = parsers.it(input);

    assertEquals(result[0].text, "word", "Should extract word");
    assertEquals(result[0].dict_form, "", "Should handle empty metadata");
    assertEquals(result[0].word_pos, "", "Should have empty POS");
    assertEquals(result[0].gender, "x", "Should default to x gender");
  })
)
  passed++;
else failed++;

if (
  runTest("Partial metadata", () => {
    const input = "(word)[lemma]";
    const result = parsers.it(input);

    assertEquals(result[0].dict_form, "lemma", "Should extract lemma");
    assertEquals(result[0].word_pos, "", "Should handle missing POS");
    assertEquals(result[0].gender, "x", "Should default gender");
  })
)
  passed++;
else failed++;

if (
  runTest("Only pipes (malformed alternatives)", () => {
    const input = "(word)[|||]";
    const result = parsers.it(input);

    assertEquals(result[0].dict_form, "", "Should handle multiple pipes");
  })
)
  passed++;
else failed++;

if (
  runTest("Special characters in plain text", () => {
    const input = "Hello, world! How are you?";
    const result = parsers.it(input);

    assertEquals(result.length, 1, "Should treat as plain text");
    assertEquals(
      result[0].text,
      "Hello, world! How are you?",
      "Should preserve punctuation",
    );
  })
)
  passed++;
else failed++;

if (
  runTest("Accented characters", () => {
    const input = "(café)[café,noun,m] (naïve)[naïve,adj]";
    const result = parsers.it(input);

    assertEquals(
      result[0].text,
      "café",
      "Should handle accented chars in word",
    );
    assertEquals(
      result[0].dict_form,
      "café",
      "Should handle accented chars in metadata",
    );
    assertEquals(result[2].text, "naïve", "Should handle diaeresis");
  })
)
  passed++;
else failed++;

// Summary
console.log("\n" + "=".repeat(50));
console.log(`Tests completed: ${passed + failed}`);
console.log(`✓ Passed: ${passed}`);
console.log(`✗ Failed: ${failed}`);
console.log("=".repeat(50));

process.exit(failed > 0 ? 1 : 0);
