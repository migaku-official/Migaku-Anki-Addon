const assert = require("assert");
const fs = require("fs");
const path = require("path");

const repoRoot = path.join(__dirname, "..");
const packageJson = JSON.parse(fs.readFileSync(path.join(repoRoot, "package.json"), "utf8"));
const description = fs.readFileSync(path.join(repoRoot, "ankiweb.html"), "utf8");
const releaseAssetUrls = description.match(
  /https:\/\/raw\.githubusercontent\.com\/migaku-official\/Migaku-Anki-Addon\/[^/]+\/docs\/assets\//g,
) || [];

assert.match(packageJson.version, /^\d+\.\d+\.\d+$/);
assert.ok(releaseAssetUrls.length > 0);
// The images are served from the release's tag, which is the version with a leading "v".
assert.ok(releaseAssetUrls.every((url) => url.endsWith(`/v${packageJson.version}/docs/assets/`)));

console.log("✓ release metadata points every AnkiWeb asset URL at the release's tag");
