const { copyFileSync, mkdirSync, readFileSync, readdirSync, writeFileSync } = require('node:fs');
const { dirname, join } = require('node:path');

const packageDir = dirname(require.resolve('kuromoji/package.json'));
const destination = join(__dirname, '..', 'public', 'furigana-assets');
const dictSource = join(packageDir, 'dict');
const dictTarget = join(destination, 'dict');

mkdirSync(dictTarget, { recursive: true });

// The app server allows .txt static assets. Kuromoji requests the dictionaries
// as array buffers, so the gzip bytes can be served with this extra suffix.
const browserScript = readFileSync(join(packageDir, 'build', 'kuromoji.js'), 'utf8');
const dictFiles = readdirSync(dictSource);
const publishedScript = dictFiles.reduce((script, file) => script.replaceAll(file, file + '.txt'), browserScript);
writeFileSync(join(destination, 'kuromoji.js'), publishedScript);
for (const file of dictFiles) {
  copyFileSync(join(dictSource, file), join(dictTarget, file + '.txt'));
}
for (const file of ['LICENSE-2.0.txt', 'NOTICE.md']) {
  copyFileSync(join(packageDir, file), join(destination, file));
}
