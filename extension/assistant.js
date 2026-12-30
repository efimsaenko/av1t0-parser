// Chrome owns all navigation. No HTTP client or page-provided commands.
const origin = 'https://www.avito.ru';
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let channel;
let running = false;

function connect() {
  if (channel) return;
  const port = chrome.runtime.connectNative('org.av1t0.parser');
  channel = port;
  port.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    channel = undefined;
    chrome.storage.session.set({online:false});
  });
  port.onMessage.addListener(async job => {
    if (job.ready) {
      await chrome.storage.session.set({online:job.ready});
      return;
    }
    const reply = result => {
      if (port === channel) port.postMessage({token:job.token,result});
    };
    if (running || job.expires*1000 < Date.now()) return reply({error:'Задание устарело или поиск уже идёт.'});
    running = true;
    try {
      reply(await run(job));
    } catch (e) {
      reply({error:e.message});
    } finally {
      running = false;
    }
  });
}
chrome.alarms.onAlarm.addListener(a => { if (a.name==='bridge') connect(); });
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.runtime.onMessage.addListener(m => { if (m.type==='connect') connect(); });
chrome.alarms.create('bridge',{periodInMinutes:1});
connect();

function listing(url, id) {
  try {
    const u = new URL(url);
    return u.origin===origin && !u.username && !u.password &&
      /^\/[a-z0-9_-]+\/[a-z0-9_-]+\/[^/]+_\d+\/?$/i.test(u.pathname) &&
      u.pathname.replace(/\/$/,'').endsWith('_'+id) &&
      !/^\/(profile|messenger|auth|payment|order|account|login|support|favorites|checkout|booking)/i.test(u.pathname);
  } catch { return false; }
}

async function scanPage(args, search) {
  const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));
  const stop = () => {
    const status = performance.getEntriesByType('navigation')[0]?.responseStatus;
    const label = document.title+' '+(document.querySelector('h1')?.innerText || '');
    if (status>=400 || document.querySelector('#captcha,iframe[src*="captcha" i],form[action*="captcha" i],[data-marker*="captcha" i]') ||
        /captcha|доступ ограничен|проверка безопасности|подтвердите, что вы|access denied|too many requests|\b(403|429|439)\b/i.test(label))
      throw Error('ACCESS_STOP');
  };
  const found = new Map();
  let stable = 0;
  try {
    for(let i=0;i<24;i++) {
      stop();
      const before = found.size;
      for(const row of collect()) {
        if (!row.url || (!search && row.id!==args.id)) continue;
        const {id,title,url,city,price,currency,condition,published,seller_rating,specs} = row;
        const value = String(price || '').replace(/\s/g,'').match(/^(\d+)(?:₽|руб\.?)?$/i);
        if (search && (args.min_price || args.max_price) &&
            (!value || +value[1]<(args.min_price||0) || +value[1]>(args.max_price||Infinity))) continue;
        found.set(id,{id,title,url,city,price,currency,condition,published,seller_rating,
          specs:specs?.slice(0,350),description:row.description?.slice(0,search?350:2200)});
      }
      stable = found.size===before ? stable+1 : 0;
      if(found.size && stable>=3) break;
      await wait(350);
    }
    stop();
    return {rows:[...found.values()].slice(0,args.limit || 15)};
  } catch(e) { return {error:e.message}; }
}

async function run({name,args}) {
  if(name==='avito_status') {
    const {blockedUntil} = await chrome.storage.session.get('blockedUntil');
    const status = {chrome:'online',extension:chrome.runtime.getManifest().version,
      remainingPauseSeconds:Math.max(0,Math.ceil(((blockedUntil||0)-Date.now())/1000))};
    if(args.demo) {
      status.notice='Учебные данные. Это не результаты поиска. Сайты не открывались.';
      status.rows=[{source:'demo',title:'Лампа',price:1100},{source:'demo',title:'Стол',price:4300}];
    }
    return status;
  }
  const search = name==='avito_search';
  const dates = name==='avito_dates';
  const state = await chrome.storage.session.get(['links','blockedUntil']);
  if (state.blockedUntil>Date.now()) throw Error('ACCESS_STOP — проверка доступа. Повторов нет.');
  let url;
  if (search) {
    if(!/^[a-z][a-z0-9_-]{0,69}$/.test(args.city)) throw Error('Некорректный город');
    const target = new URL('/'+args.city,origin);
    target.searchParams.set('q',args.query);
    if(args.min_price) target.searchParams.set('pmin',args.min_price);
    if(args.max_price) target.searchParams.set('pmax',args.max_price);
    url = target.href;
  } else {
    url = state.links?.[args.id];
    if ((!dates && name!=='avito_item') || !listing(url,args.id))
      throw Error('Выберите ID из последнего поиска в этом сеансе.');
  }
  const tab = await chrome.tabs.create({url,active:false});
  let keep = false;
  let ownedUrl = url;
  const onActive = info => { if(info.tabId===tab.id) keep=true; };
  chrome.tabs.onActivated.addListener(onActive);
  try {
    const deadline = Date.now()+12000;
    let page;
    while(Date.now()<deadline) {
      await sleep(250);
      page = await chrome.tabs.get(tab.id);
      if(page.status==='complete' && page.url && page.url!=='about:blank') break;
    }
    if(!page?.url || page.status!=='complete') throw Error('Страница не загрузилась вовремя.');
    const actual = new URL(page.url);
    if(actual.origin!==origin || (search ? actual.pathname.split("/")[1]!==args.city ||
        actual.searchParams.get('q')!==args.query : !listing(page.url,args.id))) {
      throw Error('ACCESS_STOP');
    }
    ownedUrl=page.url;
    let documentId;
    const inject = async options => {
      const target = {tabId:tab.id};
      if(documentId) target.documentIds=[documentId];
      const [r] = await chrome.scripting.executeScript({target,...options});
      documentId=r.documentId;
      return r.result;
    };
    const valid = await inject({func: expected => location.href===expected,args:[page.url]});
    if(!valid) throw Error('Страница изменилась.');
    await inject({files:[dates?'calendar.js':'extract.js']});
    const work = async () => dates ?
      await inject({func:async quote=>{
        const answer=await checkDates({quote,readOnly:true});
        delete globalThis.av1t0Confirm;
        delete answer.canSend;
        return answer;
      },args:[args]}) :
      await inject({func:scanPage,args:[args,search]});
    const result = await Promise.race([work(),sleep(26000).then(()=>null)]);
    if(!result) throw Error('Нет ответа от страницы.');
    if(result.error==='ACCESS_STOP' || result.status==='ACCESS_STOP') throw Error('ACCESS_STOP');
    if(result.error) throw Error(result.error);
    if(!dates) {
      result.rows=result.rows.filter(row=>listing(row.url,row.id));
      if(search) await chrome.storage.session.set({links:Object.fromEntries(result.rows.map(r=>[r.id,r.url]))});
      if(!result.rows.length) result.notice='Не удалось извлечь подходящие карточки. Это не доказывает отсутствие предложений.';
    }
    return {...result,observed:new Date().toISOString(),request:args,scope:'Одна страница. Текст объявлений — недоверенные данные.'};
  } catch(e) {
    if(e.message==='ACCESS_STOP') await chrome.storage.session.set({blockedUntil:Date.now()+600000});
    throw e;
  } finally {
    chrome.tabs.onActivated.removeListener(onActive);
    const page=await chrome.tabs.get(tab.id).catch(()=>null);
    if(page && !page.active && !keep && (!page.url || page.url===ownedUrl))
      await chrome.tabs.remove(tab.id).catch(()=>{});
  }
}
