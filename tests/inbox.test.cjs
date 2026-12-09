const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
const ctx=vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../admin/vendor-leads/inbox.js'),'utf8'),ctx);
const {filter,vendorCsv}=ctx.BandStandInbox;
const filtered=(...args)=>Array.from(filter(...args));
const vendor={formSource:'food_vendor_inquiry',vendorKey:'food-fixture',status:'New',
  answers:{businessName:'=Example',email:'food@example.test',eventsInterestedIn:['College fairs']}};
const program={formSource:'program_interest',answers:{name:'Sample Director',school:'Sample High',role:'Band Director',interests:['BandStand TV']}};
const unknown={formSource:'unknown',answers:{email:'old@example.test'}};
test('combine form, status, keyword, and interest filters',()=>{
  assert.deepEqual(filtered([vendor,program,unknown],{search:'college',type:'food_vendor_inquiry',interest:'College fairs',status:'New'}),[vendor]);
  assert.deepEqual(filtered([vendor,program,unknown],{role:'Band Director',interest:'BandStand TV'}),[program]);
  assert.deepEqual(filtered([vendor,program,unknown],{type:'unknown'}),[unknown]);
  assert.deepEqual(filtered([vendor,program,unknown],{type:'unknown',status:'New'}),[]);
});
test('exports only shown vendor rows and treats spreadsheet formulas as text',()=>{
  const csv=vendorCsv([vendor,program,unknown]);
  assert.ok(csv.includes('"\'=Example"'));
  assert.ok(csv.includes('food@example.test'));
  assert.ok(!csv.includes('Sample Director'));
  assert.ok(!csv.includes('old@example.test'));
  assert.ok(!csv.includes('food-fixture'));
});
test('questionnaire can be found by industry or opportunity and exported with its answers',()=>{
  const questionnaire={formSource:'vendor_questionnaire',vendorKey:'vendor-fixture',status:'New',
    answers:{businessName:'Sample Apparel',industry:'Apparel & merchandise',businessDescription:'Custom shirts',eventsInterestedIn:['Digital advertising']}};
  assert.deepEqual(filtered([vendor,questionnaire],{search:'apparel',type:'vendor_questionnaire',interest:'Digital advertising'}),[questionnaire]);
  const csv=vendorCsv([questionnaire]);
  assert.ok(csv.includes('Vendor business questionnaire'));
  assert.ok(csv.includes('Apparel & merchandise'));
  assert.ok(csv.includes('Custom shirts'));
});
