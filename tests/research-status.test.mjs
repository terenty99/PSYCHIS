import test from 'node:test';
import assert from 'node:assert/strict';
import { cardCategoryLabel, cardStatusLabel, researchStatusLabel } from '../src/utils/researchStatus.js';

test('legacy verification and numeric confidence labels are not endorsed', () => {
  for (const status of ['peer reviewed', 'crawled live', 'VERIFIED', 'empirically proven', '99.1% confidence']) {
    assert.equal(researchStatusLabel(status), 'Unverified status');
  }
  assert.equal(researchStatusLabel('Illustrative example'), 'Illustrative example');
  assert.equal(researchStatusLabel('live web retrieval'), 'live web retrieval');
  assert.equal(researchStatusLabel(undefined), 'Research artifact');
});

test('card metadata simplifies labels while preserving meaning and meaningful statuses', () => {
  assert.equal(cardCategoryLabel('higher education / research university'), 'Higher education · research university');
  assert.equal(cardCategoryLabel('technology // consumer electronics'), 'Technology · consumer electronics');
  assert.equal(cardCategoryLabel('USD/RUB'), 'USD/RUB');
  assert.equal(cardCategoryLabel('verified web intelligence // tavily'), 'Tavily search');
  assert.equal(cardStatusLabel('ACTIVE'), '');
  assert.equal(cardStatusLabel('live web retrieval', 'verified web intelligence // tavily'), '');
  assert.equal(cardStatusLabel('live web retrieval', 'higher education'), 'Web result');
  assert.equal(cardStatusLabel('Published'), 'Published');
  assert.equal(cardStatusLabel('verified'), 'Unverified status');
  assert.equal(cardStatusLabel('Illustrative example'), 'Illustrative example');
});
