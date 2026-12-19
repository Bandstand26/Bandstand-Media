const { readFileSync } = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const test = require('node:test');

const root = path.join(__dirname, '..');
const html = readFileSync(path.join(root, 'partners.html'), 'utf8');

test('public chooser keeps unindexed referral page and both destinations', () => {
  assert.match(html, /name="robots" content="noindex, follow"/);
  assert.match(html, /<script src="\/partner-links\.js\?v=bandstand-affiliate-api-1" defer><\/script>/);
  assert.match(html, /data-partner-destination="ecriture" href="https:\/\/getecriture\.com\/#pricing" rel="sponsored noreferrer"/);
  assert.match(html, /data-partner-destination="podiumora" href="https:\/\/lepodium\.site\/account\?mode=signup" rel="sponsored noreferrer"/);
  assert.equal((html.match(/data-partner-destination=/g) || []).length, 2);
});

test('real product art ships locally, and only Podiumora advertises a trial', () => {
  assert.match(html, /src="\/images\/partners\/ecriture\.jpg"/);
  assert.match(html, /src="\/images\/partners\/podiumora\.webp"/);
  const jpg = readFileSync(path.join(root, 'images/partners/ecriture.jpg'));
  const webp = readFileSync(path.join(root, 'images/partners/podiumora.webp'));
  assert.equal(jpg.subarray(0, 2).toString('hex'), 'ffd8');
  assert.equal(webp.subarray(8, 12).toString(), 'WEBP');
  const ecriture = html.match(/<article class="feature partner-ecriture"[\s\S]*?<\/article>/)[0];
  const podiumora = html.match(/<article class="feature partner-podiumora"[\s\S]*?<\/article>/)[0];
  assert.doesNotMatch(ecriture, /free trial/i);
  assert.match(podiumora, /14-day free trial on Podiumora plans/);
  assert.match(podiumora, /unless you cancel/);
});
