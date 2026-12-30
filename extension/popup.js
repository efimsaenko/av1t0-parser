const el = id => document.getElementById(id);
const show = text => { el('result').textContent = text; };
let intent;
let busy = false;

function cancel() {
  intent = undefined;
  el('approve').checked = false;
  el('send').disabled = true;
  el('review').hidden = true;
}
async function refresh() {
  const count = Object.keys((await chrome.storage.session.get('rows')).rows || {}).length;
  el('count').textContent = 'В подборке · ' + count;
  for (const id of ['csv','json','clear']) el(id).disabled = busy || !count;
}
async function task(fn) {
  if (busy) return;
  busy = true;
  const controls = [...document.querySelectorAll('button,input')];
  controls.forEach(n => n.disabled = true);
  try {
    await fn();
  } catch (e) {
    cancel();
    show(e.message || 'Ошибка расширения');
  } finally {
    busy = false;
    controls.forEach(n => n.disabled = false);
    el('send').disabled = !intent || !el('approve').checked;
    await refresh();
  }
}
async function target() {
  const [tab] = await chrome.tabs.query({active:true,currentWindow:true});
  if (!tab?.url) throw Error('Откройте расширение на странице выдачи.');
  const url = new URL(tab.url);
  if (!/^https:\/\/(?:(?:www|m)\.)?avito\.ru$/.test(url.origin) ||
      /^\/(profile|messenger|auth|payment|order|account|login|support|favorites|checkout|booking)/i.test(url.pathname))
    throw Error('Нужна публичная выдача или карточка Авито.');
  return {tabId:tab.id, path:url.origin+url.pathname};
}
async function inject(tab, options) {
  const [reply] = await chrome.scripting.executeScript({
    target:tab.documentId ? {tabId:tab.tabId,documentIds:[tab.documentId]} : {tabId:tab.tabId},
    ...options
  });
  if (!reply?.documentId) throw Error('Вкладка изменилась.');
  tab.documentId = reply.documentId;
  return reply.result;
}
async function merge(items) {
  await navigator.locks.request('av1t0-rows',async()=>{
    const rows = (await chrome.storage.session.get('rows')).rows || {};
    const before = Object.keys(rows).length;
    for (const item of items) {
      rows[item.id] = {...rows[item.id],...item,seen:new Date().toISOString()};
    }
    await chrome.storage.session.set({rows});
    show('Получено ' + items.length + ' · новых ' + (Object.keys(rows).length-before));
  });
}
el('scan').onclick = () => task(async()=>{
  cancel();
  const tab = await target();
  await inject(tab,{files:['extract.js']});
  const result = await inject(tab,{func:path=>{
    if (location.origin+location.pathname!==path || document.querySelector('[data-marker*="captcha" i],iframe[src*="captcha" i],#captcha') ||
        /доступ ограничен|captcha|проверка безопасности|подтвердите, что вы/i.test(document.title+' '+document.querySelector('h1')?.innerText) ||
        [403,429,439].includes(performance.getEntriesByType('navigation')[0]?.responseStatus)) return null;
    return collect().map(({id,title,url,city,price,currency,published,seller_rating,condition})=>
      Object.fromEntries(Object.entries({id,title,url,city,price,currency,published,seller_rating,condition}).filter(([,v])=>v)));
  },args:[tab.path]});
  if (!result) throw Error('Остановка. Проверьте доступ к странице.');
  if (!result.length) throw Error('Карточек нет. Проверьте страницу и дождитесь выдачи.');
  await merge(result);
});
el('demo').onclick = () => task(async()=>{
  cancel();
  const fixture = document.createElement('div');
  for (const [id,name,price] of [['1','Лампа','1200'],['2','Стол','4300'],['1','Лампа','1100']]) {
    const card = document.createElement('article');
    card.dataset.id=id;
    const h=document.createElement('h2');
    h.textContent=name;
    const p=document.createElement('span');
    p.setAttribute('itemprop','price');
    p.textContent=price;
    card.append(h,p);
    fixture.append(card);
  }
  document.body.append(fixture);
  try {
    const rows=collect().map(row=>({...row,id:'demo-'+row.id,source:'demo'}));
    if (rows.length!==2) throw Error('Ошибка учебного примера');
    await merge(rows);
    show('Учебный пример · 3 карточки → 2 уникальные. Скачайте JSON.');
  } finally { fixture.remove(); }
});
function cell(v) {
  let s=String(v??'').replace(/[\x00-\x1f]/g,' ');
  if (/^[\s\u200b-\u200f]*[=+@\-]/u.test(s)) s="'"+s;
  return '"'+s.replaceAll('"','""')+'"';
}
for (const format of ['csv','json']) el(format).onclick = () => task(async()=>{
  const rows=Object.values((await chrome.storage.session.get('rows')).rows || {});
  if (!rows.length) return;
  const cols=['id','title','price','currency','city','url','published','condition','seller_rating','seen','source'];
  const body=format==='json' ? JSON.stringify(rows,null,2) :
    '\uFEFF'+[cols.join(';'),...rows.map(row=>cols.map(k=>cell(row[k])).join(';'))].join('\r\n');
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([body],{type:format==='json'?'application/json':'text/csv;charset=utf-8'}));
  a.download='av1t0-'+Date.now()+'.'+format;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  show('Проверьте загрузки Chrome · '+rows.length+' записей');
});
el('clear').onclick=()=>task(async()=>{
  if (!confirm('Очистить подборку в этом сеансе? Скачанные файлы сохранятся.')) return;
  await navigator.locks.request('av1t0-rows',()=>chrome.storage.session.remove('rows'));
  cancel();show('Подборка очищена');
});
el('rental').oninput=cancel;
el('rental').onsubmit=event=>{
  event.preventDefault();
  task(async()=>{
    cancel();
    const tab=await target();
    const id=tab.path.match(/\/doma_dachi_kottedzhi\/[^/]+_(\d+)\/?$/)?.[1];
    if(!id) throw Error('Откройте карточку посуточного дома.');
    const start=el('start').value,end=el('end').value,guests=Number(el('guests').value);
    const days=(Date.parse(end)-Date.parse(start))/86400000;
    if(!(days>=1 && days<=31 && Number.isInteger(guests) && guests>=1 && guests<=30)) throw Error('Выберите от 1 до 31 ночи и от 1 до 30 взрослых.');
    show('Проверяю календарь. Оставьте окно открытым.');
    await inject(tab,{files:['calendar.js']});
    const result=await inject(tab,{func:job=>{
      delete globalThis.av1t0Confirm;
      if(location.origin+location.pathname!==job.path) return null;
      return checkDates(job);
    },args:[{quote:{start,end,guests,id},path:tab.path}]});
    if(result?.status!=='quoted'){
      const reasons={arrival_disabled:'Заезд недоступен',departure_disabled:'Выезд недоступен',
        guest_limit:'Превышено число гостей',ACCESS_STOP:'Проверка доступа. Остановка.'};
      throw Error(result?.warning || reasons[result?.status] || 'Интервал или сумма не подтверждены. Проверьте календарь вручную.');
    }
    const label=result.title+' №'+id+' · '+start+' — '+end+' · взрослых '+guests+' · '+result.total+' ₽';
    show(label);
    if(result.canSend){
      intent=tab;
      el('offer').textContent=label;
      el('review').hidden=false;
    }
  });
};
el('approve').onchange=()=>{el('send').disabled=!intent || !el('approve').checked;};
el('cancel').onclick=()=>{cancel(); show('Отменено. Заявка не отправлена.');};
el('send').onclick=e=>{
  if(!e.isTrusted || !intent || !el('approve').checked) return;
  const tab=intent;
  cancel();
  task(async()=>{
    const now=await target();
    if(now.tabId!==tab.tabId || now.path!==tab.path) throw Error('Страница изменилась.');
    const clicked=await inject(tab,{func:()=>{
      const action=globalThis.av1t0Confirm;
      delete globalThis.av1t0Confirm;
      return action?.() || false;
    }});
    show(clicked?'Кнопка нажата один раз. Проверьте статус на сайте.':'Условия изменились или истекла минута. Заявка не отправлена.');
  });
};
refresh();

function updateConnection(online) {
  el('connection').textContent=online?'Связь с локальным помощником есть · '+online:'Помощник не подключён. Запустите install.bat и обновите расширение. Ручной сбор доступен.';
}
chrome.storage.session.get('online').then(s=>updateConnection(s.online));
chrome.storage.onChanged.addListener((changes,area)=>{
  if(area==='session' && changes.online) updateConnection(changes.online.newValue);
});
chrome.runtime.sendMessage({type:'connect'}).catch(()=>{});
