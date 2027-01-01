// Interpret the AI's proposed action using only records on this phone.
const PhoneCommands = (() => {
  function matches(rows, args) {
    let result = rows;
    if (args.currency && args.currency !== 'ALL') result = result.filter(r => r.currency === args.currency);
    if (args.category) result = result.filter(r => r.category === args.category);
    if (args.search) result = result.filter(r => r.description.toLowerCase().includes(String(args.search).toLowerCase().trim()));
    if (args.date) result = result.filter(r => r.date === args.date);
    if (args.month) result = result.filter(r => r.date.startsWith(args.month + '-'));
    if (args.start_date) result = result.filter(r => r.date >= args.start_date);
    if (args.end_date) result = result.filter(r => r.date <= args.end_date);
    return result;
  }
  function report(rows, name, args) {
    const filtered = matches(rows, args);
    const period = args.month || (args.start_date ? args.start_date + ' to ' + (args.end_date || '') : 'All time');
    if (name === 'list_expenses') {
      const limit = Number.isInteger(args.limit) ? Math.max(1, Math.min(50,args.limit)) : 10;
      return {type:'list', period, expenses:filtered.slice(0,limit).map(r => ({...r,amount:money(r.amount_minor,r.currency)}))};
    }
    const currencies = [...new Set(filtered.map(r => r.currency))];
    if (!currencies.length) return {type:'multi',period,search:args.search,reports:[]};
    const reports = currencies.map(currency => {
      const group = filtered.filter(r => r.currency === currency), totals = {};
      for (const r of group) totals[r.category] = (totals[r.category] || 0) + r.amount_minor;
      return {type:'summary',period,currency,count:group.length,search:args.search,category:args.category,
        total:money(Object.values(totals).reduce((a,b)=>a+b,0),currency),
        categories:Object.fromEntries(Object.entries(totals).map(([k,v])=>[k,money(v,currency)]))};
    });
    return {type:'multi',period,search:args.search,reports};
  }
  function deletion(rows, args) {
    const ids = [...(Array.isArray(args.expense_ids) ? args.expense_ids : []), ...(args.expense_id != null ? [args.expense_id] : [])];
    const terms = [...(Array.isArray(args.searches) ? args.searches : []), ...(args.search ? [args.search] : [])];
    if (!ids.length && !terms.length) throw new Error('Give an expense ID or description.');
    const scoped = matches(rows, {date:args.date,currency:args.currency});
    const found = new Map();
    for (const id of ids) {
      const row = scoped.find(r => r.id === id && (!args.search || r.description.toLowerCase().includes(String(args.search).toLowerCase())));
      if (!row) throw new Error('Expense ID ' + id + ' was not found.');
      found.set(row.id,row);
    }
    for (const term of terms) {
      if (typeof term !== 'string' || !term.trim()) throw new Error('Enter a description.');
      const matching = scoped.filter(r => r.description.toLowerCase().includes(term.trim().toLowerCase()));
      if (!matching.length) throw new Error('No expenses match ' + term + '.');
      if (matching.length > 1 && args.all_matches !== true && !ids.length)
        throw new Error('Several expenses match ' + term + '. Give IDs or say all.');
      for (const row of matching) found.set(row.id,row);
    }
    if (found.size > 50) throw new Error('Please select at most 50 expenses.');
    return [...found.values()];
  }
  async function execute(action, rows) {
    if (!action || typeof action.arguments !== 'object' || !action.arguments) throw new Error('Invalid AI response.');
    const {name,arguments:args} = action;
    if (name === 'clarify') return {question:args.question || 'Please clarify your command.'};
    if (name === 'add_expense') {
      const id = await PhoneStore.add(args);
      return {id,data:args};
    }
    if (name === 'get_summary' || name === 'list_expenses') return {answer:report(rows,name,args)};
    if (name === 'delete_expense') return {localDelete:deletion(rows,args)};
    if (name === 'update_expense') {
      const old = rows.find(r => r.id === args.expense_id);
      if (!old) throw new Error('Expense not found.');
      const values = {description:old.description,amount:(old.amount_minor/100).toFixed(2),currency:old.currency,category:old.category,date:old.date};
      for (const key of Object.keys(values)) if (args[key] != null) values[key] = args[key];
      PhoneStore.fromInput(values);
      return {localUpdate:{id:old.id,values}};
    }
    throw new Error('This command is not available on the phone.');
  }
  return {execute};
})();
