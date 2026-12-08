// Copies the WHO 2006 day-indexed LMS tables shipped with @flame-cai/anthro into public/who/
// so the PWA can compute z-scores on the device (and precache them for offline use).
import { copyFileSync, mkdirSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, "..", "node_modules", "@flame-cai", "anthro", "data");
const dst = join(here, "..", "public", "who");
mkdirSync(dst, { recursive: true });
for (const name of ["wfa", "lhfa", "wfl", "wfh", "acfa"]) {
  const from = join(src, `day_${name}.json`);
  if (!existsSync(from)) {
    console.error(`missing ${from}; run npm install first`);
    process.exit(1);
  }
  copyFileSync(from, join(dst, `day_${name}.json`));
}
console.log("WHO tables copied to public/who/");
