const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const context = vm.createContext({money:(n,c)=>c+' '+(n/100).toFixed(2)});
for (const file of ['storage.js','commands.js']) {
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../mobile',file),'utf8'),context);
}
const store = vm.runInContext('PhoneStore',context);
const commands = vm.runInContext('PhoneCommands',context);
const input = {description:'Coffee',amount:'25.50',currency:'INR',category:'Food',date:'2026-12-30'};
const row = {...store.fromInput(input),id:1};

test('money and dates are validated without rounding',()=>{
  assert.equal(row.amount_minor,2550);
  for (const amount of ['', '0', '-2', '1.234', 'NaN'])
    assert.throws(()=>store.fromInput({...input,amount}));
  assert.throws(()=>store.fromInput({...input,date:'2026-02-30'}));
});
test('backup validation rejects duplicate IDs and invalid rows',()=>{
  const backup = expenses=>({format:'spend-studio',version:1,expenses});
  assert.equal(store.parseBackup(backup([row])).length,1);
  assert.throws(()=>store.parseBackup(backup([row,row])));
  assert.throws(()=>store.parseBackup(backup([{...row,amount_minor:0}])));
});
test('coffee summary uses description and keeps currencies separate',async()=>{
  const result = await commands.execute({name:'get_summary',arguments:{search:'coffee',currency:'ALL',all_time:true}},
    [row,{...row,id:2,currency:'USD',amount_minor:100},{...row,id:3,description:'Lunch'}]);
  assert.equal(result.answer.reports.length,2);
  assert.equal(result.answer.reports[0].total,'INR 25.50');
});
test('delete returns a preview and rejects ambiguous matches',async()=>{
  const action = {name:'delete_expense',arguments:{search:'coffee'}};
  assert.equal((await commands.execute(action,[row])).localDelete[0].id,1);
  await assert.rejects(commands.execute(action,[row,{...row,id:2}]));
});
