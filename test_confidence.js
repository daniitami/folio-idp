// Run with node test_confidence.js. No DOM or third-party packages required.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = {};
vm.runInNewContext(fs.readFileSync('web/confidence.js','utf8'), context);
const {buildEvidence,confidence,showConfidence} = context;
const word = (value,score)=>[value,0,0,.1,.1,score];
const find = buildEvidence([
 {words:[word('Café',90),word('molido',96),word('$10.50',74),word('F-100',97)]},
 {words:[word('F-100',82),['legacy',0,0,.1,.1]]}
]);
assert.equal(find('CAFÉ  molido').score,93);
assert.equal(find('F-100').repeated,true);
assert.equal(find('F-100').n,0);
assert.equal(find('legacy').score,null);
assert.equal(confidence('wrong',find).match,'unmatched');
assert.equal(confidence('  ',find).match,'empty');
assert.equal(find('mol'),undefined);
assert.equal(find('10'),undefined);
assert.equal(find('50'),undefined);
const badge={};
showConfidence(badge,'$10.50',find);
assert.match(badge.textContent,/74%.*Check/);
showConfidence(badge,'edited',find);
assert.equal(badge.textContent,'No match');
showConfidence(badge,'F-100',find);
assert.match(badge.textContent,/Repeated/);
console.log('OCR confidence and source matching checks passed');
