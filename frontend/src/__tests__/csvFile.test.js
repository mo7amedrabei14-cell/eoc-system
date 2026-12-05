import assert from 'node:assert/strict';
import test from 'node:test';
import { csvFilename, saveCsv, toCsv } from '../intelligence/resultPresentation.js';

// The download path is exercised with a minimal DOM: the anchor the helper
// creates is captured, so the produced file can be read back and parsed.
function withDownloadCapture(run) {
  const created = [];
  const link = {
    href: '',
    download: '',
    rel: '',
    style: {},
    click() {
      created.push({ href: this.href, name: this.download });
    },
    remove() {
      this.removed = true;
    },
  };
  const previousWindow = globalThis.window;
  const previousDocument = globalThis.document;
  globalThis.window = { setTimeout: (fn) => setTimeout(fn, 0) };
  globalThis.document = {
    body: { appendChild() {} },
    createElement: () => link,
  };
  try {
    return run(created, link);
  } finally {
    globalThis.window = previousWindow;
    globalThis.document = previousDocument;
  }
}

test('saveCsv writes a BOM-prefixed text/csv file with a .csv name', async () => {
  const rows = [
    { dimension: 'القاهرة', tasks_count: 2 },
    { dimension: 'الجيزة, الغربية', tasks_count: 1 },
    { dimension: 'وادي النطرون', tasks_count: null },
  ];
  const csv = toCsv(rows, (column) => (column === 'dimension' ? 'الفرع' : 'المهام'));

  const captured = withDownloadCapture((created) => {
    assert.equal(saveCsv(csv, csvFilename('eoc-analysis', '', 7)), true);
    return created[0];
  });

  assert.equal(captured.name, 'eoc-analysis-7.csv');

  const response = await fetch(captured.href);
  assert.match(response.headers.get('content-type'), /^text\/csv/);
  const bytes = new Uint8Array(await response.arrayBuffer());
  // UTF-8 BOM (EF BB BF) is what makes Excel read Arabic correctly.
  assert.deepEqual([...bytes.slice(0, 3)], [0xef, 0xbb, 0xbf]);

  const text = new TextDecoder('utf-8').decode(bytes.slice(3));
  assert.ok(text.startsWith('الفرع,المهام\r\n'));
  assert.ok(text.includes('\r\nالقاهرة,2\r\n'));
  assert.ok(text.includes('"الجيزة, الغربية",1\r\n'));
  assert.ok(text.endsWith('وادي النطرون,'));

  const records = text.split('\r\n');
  assert.equal(records.length, 4);
  assert.equal(records[0].split(',').length, 2);
});
