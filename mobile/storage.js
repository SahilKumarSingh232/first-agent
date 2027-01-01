// Expenses live in this browser's IndexedDB, on this device.
const PhoneStore = (() => {
  const categories = ['Food','Groceries','Transport','Housing','Utilities','Shopping','Health','Entertainment','Education','Other'];
  const currencies = ['INR','USD','EUR','GBP','CAD','AUD','SGD','AED'];
  let opening;
  function open() {
    if (!opening) opening = new Promise((resolve, reject) => {
      const req = indexedDB.open('spend-studio', 1);
      req.onupgradeneeded = () => req.result.createObjectStore('expenses', {keyPath:'id', autoIncrement:true});
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(new Error('Could not open phone storage.'));
      req.onblocked = () => reject(new Error('Close other Spend Studio tabs and retry.'));
    });
    return opening;
  }
  async function transaction(mode, work) {
    const db = await open();
    return new Promise((resolve, reject) => {
      const tx = db.transaction('expenses', mode);
      let result;
      try { work(tx.objectStore('expenses'), value => { result = value; }); }
      catch (e) { tx.abort(); reject(e); return; }
      tx.oncomplete = () => resolve(result);
      tx.onabort = tx.onerror = () => reject(new Error('Phone storage could not complete the operation.'));
    });
  }
  function validDate(value) {
    if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const date = new Date(value + 'T00:00:00Z');
    return !isNaN(date) && date.toISOString().slice(0,10) === value;
  }
  function validate(row) {
    if (!row || typeof row.description !== 'string' || !row.description.trim() || row.description.trim().length > 200)
      throw new Error('Enter a description of 1–200 characters.');
    if (!Number.isSafeInteger(row.amount_minor) || row.amount_minor <= 0 || row.amount_minor > 100000000000)
      throw new Error('Enter a valid positive amount.');
    if (!currencies.includes(row.currency) || !categories.includes(row.category) || !validDate(row.date))
      throw new Error('Choose a valid currency, category and date.');
    return {description:row.description.trim(), amount_minor:row.amount_minor, currency:row.currency, category:row.category, date:row.date};
  }
  function fromInput(input) {
    const amount = String(input.amount ?? '').trim();
    if (!/^\d+(\.\d{1,2})?$/.test(amount)) throw new Error('A valid amount is required.');
    const [whole, fraction=''] = amount.split('.');
    return validate({...input, amount_minor:Number(whole) * 100 + Number(fraction.padEnd(2,'0'))});
  }
  function list() {
    return transaction('readonly', (store, done) => {
      const req = store.getAll();
      req.onsuccess = () => done(req.result.sort((a,b) => b.date.localeCompare(a.date) || b.id-a.id));
    });
  }
  function add(input) {
    const row = fromInput(input);
    return transaction('readwrite', (store, done) => {
      const req = store.add(row); req.onsuccess = () => done(req.result);
    });
  }
  function update(id, input) {
    const row = fromInput(input);
    return transaction('readwrite', store => { store.put({...row,id}); });
  }
  function remove(ids) {
    return transaction('readwrite', store => { ids.forEach(id => store.delete(id)); });
  }
  function parseBackup(data) {
    if (!data || data.format !== 'spend-studio' || data.version !== 1 || !Array.isArray(data.expenses) || data.expenses.length > 100000)
      throw new Error('Choose a Spend Studio backup file.');
    const ids = new Set();
    return data.expenses.map(row => {
      if (!Number.isSafeInteger(row.id) || row.id < 1 || ids.has(row.id)) throw new Error('Backup contains invalid or duplicate IDs.');
      ids.add(row.id); return {...validate(row), id:row.id};
    });
  }
  function restore(records) {
    const checked = parseBackup({format:'spend-studio',version:1,expenses:records});
    return transaction('readwrite', store => { store.clear(); checked.forEach(row => store.add(row)); });
  }
  return {categories,currencies,list,add,update,remove,fromInput,parseBackup,restore};
})();
