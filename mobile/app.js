const $ = id => document.getElementById(id);
let rows = [], settings = {}, selected = new Set(), currentPage = 'record', installPrompt;
let audioContext, mediaStream, source, processor, mute, chunks = [], listening = false;
let speech = false, started = 0, lastSpeech = 0, sending = false;
const dialog = $('dialog');

function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined && text !== null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function button(text, cls, fn) {
  const el = node('button', text, cls);
  el.type = 'button'; el.addEventListener('click', fn); return el;
}
function money(minor, currency) {
  return currency + ' ' + (minor / 100).toLocaleString(undefined, {minimumFractionDigits:2, maximumFractionDigits:2});
}
async function api(path, options = {}) {
  const response = await fetch('/api' + path, {
    ...options, headers: {'Content-Type':'application/json', ...(options.headers || {})}
  });
  let body;
  try { body = await response.json(); } catch { throw new Error('Server unavailable. Please try again.'); }
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Please check your request.');
  return body;
}
const post = (path, body) => api(path, {method:'POST', body:JSON.stringify(body)});
function navigate(page) {
  if (listening) stopRecording(false);
  currentPage = page;
  $('record-page').hidden = page !== 'record'; $('expenses-page').hidden = page !== 'expenses';
  for (const name of ['record','expenses']) {
    const b = $('nav-' + name);
    b.classList.toggle('active', name === page);
    if (name === page) b.setAttribute('aria-current','page'); else b.removeAttribute('aria-current');
  }
  window.scrollTo(0,0);
  if (page === 'expenses') renderExpenses();
}
$('nav-record').onclick = () => navigate('record');
$('nav-expenses').onclick = $('view-all').onclick = () => navigate('expenses');

function expenseCard(row, selectable = false) {
  const card = node('div', null, 'expense');
  if (selectable) {
    const check = node('input'); check.type = 'checkbox'; check.checked = selected.has(row.id);
    check.setAttribute('aria-label', 'Select ' + row.description + ' ID ' + row.id);
    check.onchange = () => { check.checked ? selected.add(row.id) : selected.delete(row.id); updateSelection(); };
    card.append(check);
  }
  const details = node('div', null, 'details');
  details.append(node('strong', row.description), node('small', '#' + row.id + ' · ' + row.category + ' · ' + row.date));
  card.append(details, node('span', money(row.amount_minor, row.currency), 'amount'));
  if (selectable) card.append(button('Edit', 'text-button', () => editExpense(row)));
  return card;
}
function empty(container, message) { container.append(node('p', message, 'empty')); }
function updateSelection() {
  $('delete-selected').disabled = !selected.size;
  $('delete-selected').textContent = selected.size ? 'Delete selected (' + selected.size + ')' : 'Delete selected';
}
function renderExpenses() {
  const search = $('search').value.trim().toLowerCase(), category = $('category-filter').value;
  const filtered = rows.filter(r => (!search || r.description.toLowerCase().includes(search)) && (!category || r.category === category));
  const list = $('expense-list'); list.replaceChildren();
  filtered.forEach(r => list.append(expenseCard(r, true)));
  if (!filtered.length) empty(list, 'No matching expenses.');
  const totals = new Map();
  for (const r of rows) totals.set(r.currency, (totals.get(r.currency) || 0) + r.amount_minor);
  $('totals').replaceChildren();
  for (const [currency, total] of totals) {
    const card = node('div', null, 'total-card');
    card.append(node('small', 'All-time spending · ' + currency, 'muted'), node('strong', money(total,currency)));
    $('totals').append(card);
  }
  updateSelection();
}
async function refresh() {
  rows = await PhoneStore.list();
  const recent = $('recent'); recent.replaceChildren();
  rows.slice(0,5).forEach(r => recent.append(expenseCard(r)));
  if (!rows.length) empty(recent, 'Your saved expenses will appear here.');
  const ids = new Set(rows.map(r => r.id));
  selected = new Set([...selected].filter(id => ids.has(id)));
  renderExpenses();
}
$('search').oninput = $('category-filter').onchange = renderExpenses;
function openDialog(title) {
  const content = $('dialog-content'); content.replaceChildren(node('h2', title));
  if (!dialog.open) dialog.showModal();
  return content;
}
function closeDialog() { dialog.close(); }
function showError(container, message) {
  container.append(node('p', message, 'error'));
}
function confirmDelete(preview) {
  const content = openDialog('Confirm deletion');
  content.append(node('p', 'These expenses will be permanently deleted.'));
  for (const r of preview.records) {
    content.append(node('p', '#' + r.id + ' · ' + r.description + ' · ' + (r.amount || money(r.amount_minor,r.currency)) + ' · ' + r.date, 'answer'));
  }
  const actions = node('div', null, 'actions');
  const confirm = button('Confirm delete', 'danger', async () => {
    confirm.disabled = true;
    try {
      await PhoneStore.remove(preview.records.map(r => r.id));
      closeDialog(); selected.clear(); await refresh(); showNotice('Expenses deleted.');
    } catch (e) { showError(content, e.message); confirm.disabled = false; }
  });
  actions.append(confirm, button('Cancel', 'quiet', closeDialog)); content.append(actions);
}
$('delete-selected').onclick = () => confirmDelete({records:rows.filter(r=>selected.has(r.id))});
function editExpense(row) {
  const content = openDialog('Edit expense');
  const fields = {};
  function field(label, key, value, options) {
    const wrap = node('label', label);
    const input = node(options ? 'select' : 'input');
    if (options) options.forEach(v => { const opt = node('option',v); opt.value=v; input.append(opt); });
    else input.type = key === 'date' ? 'date' : 'text';
    input.value = value; wrap.append(input); content.append(wrap); fields[key] = input;
  }
  field('Description','description',row.description);
  field('Amount','amount',(row.amount_minor / 100).toFixed(2));
  field('Currency','currency',row.currency,settings.currencies);
  field('Category','category',row.category,settings.categories);
  field('Date','date',row.date);
  const actions = node('div',null,'actions');
  const save = button('Save changes','primary',async () => {
    save.disabled = true;
    try {
      const values = Object.fromEntries(Object.entries(fields).map(([k,v]) => [k,v.value]));
      await PhoneStore.update(row.id,values);
      closeDialog(); await refresh(); showNotice('Expense updated.');
    } catch (e) { showError(content,e.message); save.disabled=false; }
  });
  actions.append(save,button('Cancel','quiet',closeDialog)); content.append(actions);
}
function showNotice(message) {
  const result = $('result'); result.replaceChildren(node('div',message,'answer'));
}
function renderAnswer(data, parent) {
  if (data.type === 'multi') {
    parent.append(node('h3','Spending summary'),node('p',data.period,'muted'));
    if (data.search) parent.append(node('p','Description matches: ' + data.search,'muted'));
    if (!data.reports.length) parent.append(node('p','No matching expenses.'));
    data.reports.forEach(r => parent.append(node('p',r.total + ' · ' + r.count + ' expenses')));
  } else if (data.type === 'summary') {
    parent.append(node('h3',data.total),node('p',data.period + ' · ' + (data.search || data.category || 'All categories'),'muted'));
    Object.entries(data.categories).forEach(([k,v]) => parent.append(node('p',k + ' · ' + v)));
  } else if (data.type === 'list') {
    parent.append(node('h3','Expense list'),node('p',data.period,'muted'));
    data.expenses.forEach(r => parent.append(node('p','#' + r.id + ' · ' + r.description + ' · ' + r.amount + ' · ' + r.date)));
    if (!data.expenses.length) parent.append(node('p','No matching expenses.'));
  } else if (data.type === 'budget') {
    parent.append(node('h3','Budget status'),node('p',data.period,'muted'));
    data.budgets.forEach(b => parent.append(node('p',b.category + ' · Remaining ' + b.remaining)));
    if (!data.budgets.length) parent.append(node('p','No budgets set.'));
  }
}
function handleVoice(result) {
  const box = $('result'); box.replaceChildren();
  if (result.pending_delete) { confirmDelete(result.pending_delete); return; }
  if (result.localDelete) { confirmDelete({records:result.localDelete}); return; }
  if (result.localUpdate) {
    const {id,values} = result.localUpdate;
    const content = openDialog('Confirm expense update');
    content.append(node('p','#' + id + ' · ' + values.description + ' · ' + values.currency + ' ' + values.amount + ' · ' + values.date));
    content.append(button('Confirm update','primary',async()=>{
      try { await PhoneStore.update(id,values); closeDialog(); await refresh(); showNotice('Expense updated.'); }
      catch(e) { showError(content,e.message); }
    }),button('Cancel','quiet',closeDialog));
    return;
  }
  const card = node('div',null,'answer');
  if (result.id) {
    const d = result.data;
    card.append(node('h3','Expense saved'),node('p',d.description + ' · ' + d.currency + ' ' + d.amount));
  } else if (result.answer) renderAnswer(result.answer, card);
  else card.append(node('h3','More information needed'),node('p',result.question || 'Please try again.'));
  if (result.transcript) card.append(node('p','Heard: ' + result.transcript,'muted'));
  box.append(card);
}

async function processIntent(response) {
  const result = await PhoneCommands.execute(response.action, await PhoneStore.list());
  handleVoice({...result,transcript:response.transcript});
  await refresh();
}

$('command-form').onsubmit = async event => {
  event.preventDefault();
  const text = $('command-text').value.trim();
  if (!text || sending) return;
  sending = true;
  const submit = event.currentTarget.querySelector('button');
  submit.disabled = true;
  try {
    await processIntent(await post('/interpret-text',{text}));
    $('command-text').value = '';
  } catch(e) { showNotice(e.message); }
  finally { sending = false; submit.disabled = false; }
};

$('export-backup').onclick = async () => {
  try {
    const data = {format:'spend-studio',version:1,exported_at:new Date().toISOString(),expenses:await PhoneStore.list()};
    const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
    const link = document.createElement('a');
    link.href = url; link.download = 'spend-studio-backup-' + new Date().toISOString().slice(0,10) + '.json';
    document.body.append(link); link.click(); link.remove();
    setTimeout(()=>URL.revokeObjectURL(url), 1000);
    $('backup-status').textContent = 'Backup download requested.';
  } catch(e) { $('backup-status').textContent = e.message; }
};
$('import-backup').onclick = () => $('backup-file').click();
$('backup-file').onchange = async event => {
  const file = event.target.files[0];
  event.target.value = '';
  if (!file) return;
  try {
    if (file.size > 30_000_000) throw new Error('Backup is too large.');
    const records = PhoneStore.parseBackup(JSON.parse(await file.text()));
    const content = openDialog('Restore backup');
    content.append(node('p','This replaces all expenses on this device with the ' + records.length + ' records in the backup. Export your current records first if needed.'));
    const actions = node('div',null,'actions');
    const confirm = button('Replace and restore','danger',async()=>{
      confirm.disabled = true;
      try {
        await PhoneStore.restore(records); selected.clear(); closeDialog(); await refresh();
        $('backup-status').textContent = 'Backup restored.';
      } catch(e) { showError(content,e.message); confirm.disabled = false; }
    });
    actions.append(confirm,button('Cancel','quiet',closeDialog)); content.append(actions);
  } catch(e) { $('backup-status').textContent = 'Could not read backup: ' + e.message; }
};

function cleanup() {
  listening = false;
  if (processor) { processor.onaudioprocess=null; processor.disconnect(); }
  if (source) source.disconnect();
  if (mute) mute.disconnect();
  if (mediaStream) mediaStream.getTracks().forEach(t => t.stop());
  if (audioContext && audioContext.state !== 'closed') audioContext.close().catch(()=>{});
  processor = source = mute = mediaStream = audioContext = null;
  $('mic').classList.remove('listening'); $('mic').setAttribute('aria-label','Start recording');
  $('cancel-recording').hidden = true;
}
function wavBase64(parts, rate) {
  const count = parts.reduce((n,p)=>n+p.length,0), input = new Float32Array(count);
  let pos=0; for (const part of parts) { input.set(part,pos); pos+=part.length; }
  const target=16000, length=Math.floor(count*target/rate), buffer=new ArrayBuffer(44+length*2), view=new DataView(buffer);
  const str=(offset,s)=>{for(let i=0;i<s.length;i++) view.setUint8(offset+i,s.charCodeAt(i));};
  str(0,'RIFF'); view.setUint32(4,36+length*2,true); str(8,'WAVE'); str(12,'fmt ');
  view.setUint32(16,16,true); view.setUint16(20,1,true); view.setUint16(22,1,true);
  view.setUint32(24,target,true); view.setUint32(28,target*2,true); view.setUint16(32,2,true);
  view.setUint16(34,16,true); str(36,'data'); view.setUint32(40,length*2,true);
  for(let i=0;i<length;i++){
    const a=Math.floor(i*rate/target), b=Math.max(a+1,Math.floor((i+1)*rate/target));
    let sum=0; for(let j=a;j<b&&j<count;j++) sum+=input[j];
    const v=Math.max(-1,Math.min(1,sum/(b-a))); view.setInt16(44+i*2,v<0?v*32768:v*32767,true);
  }
  const bytes=new Uint8Array(buffer); let binary='';
  for(let i=0;i<bytes.length;i+=8192) binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(binary);
}
async function stopRecording(submit) {
  if (!listening) return;
  const parts=chunks, rate=audioContext.sampleRate, hasSpeech=speech;
  cleanup(); chunks=[];
  if (!submit || !hasSpeech) { $('mic-status').textContent='Tap to record'; return; }
  sending=true; $('mic').disabled=true; $('mic-status').textContent='Processing…';
  const recording={id:crypto.randomUUID(),mime:'audio/wav',audio:wavBase64(parts,rate)};
  try {
    await processIntent(await post('/interpret',recording));
  } catch (e) {
    const box=$('result'); box.replaceChildren(node('div',e.message,'answer'));
    const retry=button('Retry same recording','quiet',async()=>{
      retry.disabled=true;
      try { await processIntent(await post('/interpret',recording)); }
      catch(err){ showNotice(err.message); }
    }); box.append(retry);
  } finally { sending=false; $('mic').disabled=false; $('mic-status').textContent='Tap to record'; }
}
$('mic').onclick = async () => {
  if (listening) { await stopRecording(true); return; }
  if (sending) return;
  if (!navigator.mediaDevices?.getUserMedia) {
    $('mic-status').textContent='Microphone needs HTTPS'; return;
  }
  $('mic').disabled=true;
  try {
    mediaStream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});
    audioContext=new AudioContext(); await audioContext.resume();
    source=audioContext.createMediaStreamSource(mediaStream);
    processor=audioContext.createScriptProcessor(4096,1,1); mute=audioContext.createGain(); mute.gain.value=0;
    chunks=[]; speech=false; started=lastSpeech=performance.now(); listening=true;
    processor.onaudioprocess=event=>{
      if(!listening) return;
      const input=event.inputBuffer.getChannelData(0); chunks.push(new Float32Array(input));
      let energy=0; for(const x of input) energy+=x*x;
      const now=performance.now();
      if(Math.sqrt(energy/input.length)>0.012){speech=true;lastSpeech=now;}
      if(speech && now-lastSpeech>=1000) stopRecording(true);
      else if(!speech && now-started>=12000){stopRecording(false);$('mic-status').textContent='No speech detected. Try again.';}
      else if(now-started>=60000){stopRecording(false);$('mic-status').textContent='Recording too long. Try again.';}
    };
    source.connect(processor); processor.connect(mute); mute.connect(audioContext.destination);
    $('mic').classList.add('listening'); $('mic').setAttribute('aria-label','Finish recording');
    $('mic-status').textContent='Listening…'; $('cancel-recording').hidden=false;
  } catch {
    cleanup(); $('mic-status').textContent='Allow microphone access and try again.';
  } finally { $('mic').disabled=false; }
};
$('cancel-recording').onclick=()=>stopRecording(false);
window.addEventListener('pagehide',cleanup);
document.addEventListener('visibilitychange',()=>{if(document.hidden && listening) stopRecording(false);});

window.addEventListener('beforeinstallprompt', event => {event.preventDefault(); installPrompt=event;});
$('install').onclick=async()=>{
  if(installPrompt){await installPrompt.prompt();installPrompt=null;return;}
  const content=openDialog('Install Spend Studio');
  content.append(node('p','On iPhone, open this site in Safari, tap Share, then Add to Home Screen.'));
  content.append(node('p','On Android, open in Chrome and choose Install app or Add to Home screen.'));
  content.append(button('Close','quiet',closeDialog));
};
function networkStatus(){ $('network-note').hidden=navigator.onLine; }
window.addEventListener('online',networkStatus); window.addEventListener('offline',networkStatus);
networkStatus();
(async()=>{
  try {
    settings={categories:PhoneStore.categories,currencies:PhoneStore.currencies};
    settings.categories.forEach(c=>{const opt=node('option',c);opt.value=c;$('category-filter').append(opt);});
    await refresh();
  } catch(e){showNotice(e.message);}
  if('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(()=>{});
})();

