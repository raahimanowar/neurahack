/** Copy the pipeline-generated dataset into the Next.js app.
 *  The single source of truth remains ../data/ui_dataset.json (built from the
 *  immutable Data_Pack/Data_Pack inputs by ../scripts/build_ui_dataset.py).
 *  Nothing under Data_Pack/ is read or written by this script.
 */
import { copyFileSync, mkdirSync, existsSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const appRoot = resolve(here, '..');
const repoRoot = resolve(appRoot, '..');

const from = resolve(repoRoot, 'data/ui_dataset.json');
const to = resolve(appRoot, 'data/ui_dataset.json');

if (!existsSync(from)) {
  throw new Error(`[sync-data] missing source: ${from}. Run: python scripts/build_ui_dataset.py`);
}
mkdirSync(dirname(to), { recursive: true });
copyFileSync(from, to);
console.log('[sync-data] data/ui_dataset.json -> app data source');
