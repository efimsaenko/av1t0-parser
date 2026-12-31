// All inputs are validated before the first tab is created.
function publicLink(raw) {
  const u = new URL(raw);
  if (u.origin!==origin || u.username || u.password ||
      !/^\/[a-z][a-z0-9_-]*(?:\/[^/]+)*\/?$/.test(u.pathname) ||
      /^\/(profile|messenger|auth|payment|order|account|login|logout|signout|support|favorites|checkout|booking|api|redirect|user|additem|settings|session|subscription|cart|action|oauth|delete|unsubscribe)/i.test(u.pathname))
    throw Error('Ожидается публичная ссылка на карточку или поиск.');
  const id = u.pathname.match(/_(\d{1,20})\/?$/)?.[1];
  if (id && listing(u.href,id)) return {id,url:u.origin+u.pathname};
  if (!u.searchParams.get('q') || !/^\/[a-z][a-z0-9_-]*(?:\/[a-zA-Z][a-zA-Z0-9_-]*)*\/?$/.test(u.pathname))
    throw Error('Для ссылки на выдачу нужен поисковый запрос q.');
  const cleaned = new URL(u.pathname,origin);
  for (const [k,v] of u.searchParams) {
    if (/^(utm_|context$)/.test(k)) continue;
    if (!['q','p','cd','pmin','pmax','s','f','radius','localPriority'].includes(k) ||
        cleaned.searchParams.has(k) || v.length>1024 || (k==='p' && !/^[1-9]\d{0,6}$/.test(v)))
      throw Error('Неизвестный параметр в поисковой ссылке. Уточните фильтры.');
    cleaned.searchParams.set(k,v);
  }
  cleaned.searchParams.sort();
  return {url:cleaned.href,city:u.pathname.split('/')[1],query:u.searchParams.get('q')};
}

async function batch(job,port) {
  const {args,name,token,profile='default'}=job;
  const slot='links:'+profile;
  const details=name==='avito_details';
  let seeds;
  const notices=[];
  if(details) {
    const saved=(await chrome.storage.session.get(slot))[slot] || {};
    seeds=args.ids.map(id=>{
      if(!listing(saved[id],id)) throw Error('Нет такого ID в последней подборке.');
      return {id,url:saved[id]};
    });
  } else if(name==='avito_links') {
    seeds=[];
    for(const [index,url] of args.urls.entries()) {
      try {
        seeds.push({...publicLink(url),source:index+1});
      } catch {
        notices.push({source:index+1,message:'Неподдерживаемая ссылка. Не открывалась.'});
      }
    }
    if(!seeds.length) throw Error('Нет подходящих публичных ссылок.');
  }
  else {
    if(!/^[a-z][a-z0-9_-]{0,69}$/.test(args.city)) throw Error('Некорректный город');
    const u=new URL('/'+args.city,origin);
    u.searchParams.set('q',args.query);
    if(args.min_price) u.searchParams.set('pmin',args.min_price);
    if(args.max_price) u.searchParams.set('pmax',args.max_price);
    seeds=[publicLink(u.href)];
  }
  const visited=new Set(), links={}, sources=[];
  let pages=0;
  if((await chrome.storage.session.get('blockedUntil')).blockedUntil>Date.now()) throw Error('ACCESS_STOP');
  if(!details) await chrome.storage.session.set({[slot]:{}});
  for(const seed of seeds) {
    const source=seed.source || seeds.indexOf(seed)+1;
    const summary={source,pages:0,duplicates:0,highestShown:0,rows:0};
    sources.push(summary);
    const target=new URL(seed.url);
    const signatures=new Set();
    while(true) {
      if(port!==channel) throw Error('Локальная связь прервана.');
      const number=Number(target.searchParams.get('p') || 1);
      const key=new URL(target);
      key.searchParams.delete('p');
      const marker=seed.id?'id:'+seed.id:key.href+'#'+number;
      if(visited.has(marker)) { summary.duplicates++; break; }
      visited.add(marker);
      let result;
      try {
        result=await run({name:seed.id?'avito_item':'avito_search',args:{...args,...seed},direct:target.href});
      } catch(e) {
        if(e.message.includes('ACCESS_STOP'))
          return {error:'ACCESS_STOP',complete:false,reason:e.message.split(':')[1] || 'UNKNOWN',failedPage:number,stoppedAt:source,pages,sources,notices};
        notices.push({page:number,source,message:e.message});
        break;
      }
      pages++;
      summary.pages++;
      if(result.verifiedBy && !seed.id) {
        const counts=summary.verifiedBy ||= {};
        counts[result.verifiedBy]=(counts[result.verifiedBy]||0)+1;
      }
      summary.highestShown=Math.max(summary.highestShown,result.highestShown || 0);
      summary.lastPage=number;
      summary.rows+=result.rows.length;
      const signature=result.signature;
      if(signature && signatures.has(signature)) {
        notices.push({source,page:number,message:'Повтор страницы. Переходы по этой ссылке остановлены.'});
        break;
      }
      if(signature) signatures.add(signature);
      for(const row of result.rows) links[row.id]=row.url;
      if(!details) await chrome.storage.session.set({[slot]:links});
      if(result.notice) notices.push({page:number,source,message:result.notice});
      for(let i=0;i<Math.max(1,result.rows.length);i+=25) {
        port.postMessage({token,progress:{source,number,highest:result.highestShown,next:result.next,observed:result.observed,pages,rows:result.rows.slice(i,i+25)}});
      }
      if(!result.next && summary.highestShown>number) {
        notices.push({source,page:number,message:'Недоступен следующий переход до показанной последней страницы.'});
        break;
      }
      if(seed.id || !result.next) break;
      if(!signature) {
        notices.push({source,page:number,message:'Пустая страница с переходом далее. Нельзя подтвердить полноту.'});
        break;
      }
      if(result.next!==number+1) {
        notices.push({source,page:number,message:'Не удалось подтвердить номер следующей страницы.'});
        break;
      }
      target.searchParams.set('p',String(result.next));
    }
  }
  return {pages,sources,notices,complete:!notices.length};
}
