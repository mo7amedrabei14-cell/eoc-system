import assert from 'node:assert/strict';
import test from 'node:test';
import { csvCell, csvFilename, toCsv } from '../intelligence/resultPresentation.js';

test('csv quotes commas, quotes and line breaks instead of breaking columns', () => {
  assert.equal(csvCell('a,b'), '"a,b"');
  assert.equal(csvCell('say "hi"'), '"say ""hi"""');
  assert.equal(csvCell('line\nbreak'), '"line\nbreak"');
  assert.equal(csvCell('plain'), 'plain');
});

test('csv keeps Arabic text intact and quotes only the ASCII delimiter', () => {
  assert.equal(csvCell('القاهرة'), 'القاهرة');
  // The Arabic comma «،» is text, not a CSV delimiter: quoting it would add
  // quotes to a value that never breaks a column.
  assert.equal(csvCell('أسر، أطفال'), 'أسر، أطفال');
  assert.equal(csvCell('أسر, أطفال'), '"أسر, أطفال"');
});

test('csv treats null and undefined as an empty field and serialises objects', () => {
  assert.equal(csvCell(null), '');
  assert.equal(csvCell(undefined), '');
  assert.equal(csvCell(0), '0');
  assert.equal(csvCell({ branch: 'الجيزة' }), '"{""branch"":""الجيزة""}"');
});

test('toCsv emits a header row, CRLF records and one field per column', () => {
  const csv = toCsv([
    { dimension: 'القاهرة', tasks_count: 12 },
    { dimension: 'الجيزة, الغربية', tasks_count: null },
  ], (column) => (column === 'dimension' ? 'الفرع' : 'المهام'));
  assert.equal(
    csv,
    'الفرع,المهام\r\nالقاهرة,12\r\n"الجيزة, الغربية",'
  );
  assert.equal(toCsv([]), '');
  assert.equal(toCsv(null), '');
});

test('toCsv unions the columns of uneven rows instead of dropping a value', () => {
  const csv = toCsv([{ a: 1 }, { b: 2 }]);
  assert.equal(csv, 'a,b\r\n1,\r\n,2');
});

test('csvFilename produces a safe .csv name without path or query punctuation', () => {
  const name = csvFilename('eoc-analysis', 'عدد المهام حسب الفرع?', 42);
  assert.ok(name.endsWith('.csv'));
  assert.ok(name.startsWith('eoc-analysis-'));
  assert.ok(!/[/\\:*?"<>|]/.test(name));
  assert.equal(csvFilename('eoc-analysis', '', 42), 'eoc-analysis-42.csv');
});
