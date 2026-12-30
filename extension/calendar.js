async function checkDates(job) {
  const {start,end,guests} = job.quote;
  delete globalThis.av1t0Confirm;
  const pause = ms => new Promise(resolve => setTimeout(resolve,ms));
  const text = n => (n?.innerText || '').replace(/\s+/g,' ').trim();
  const marker = n => n.getAttribute('data-marker') || '';
  const shown = n => n.getClientRects().length && getComputedStyle(n).visibility !== 'hidden';
  const all = (sel,scope=document) => [...scope.querySelectorAll(sel)].filter(shown);
  const elements = () => all('button,[role=button],[data-marker],input,[aria-label],[data-date],td,[role=gridcell]');
  const blocked = () => document.querySelector('iframe[src*="captcha" i],form[action*="captcha" i],#captcha,[data-marker*="captcha" i]') ||
    /captcha|доступ ограничен|проверка безопасности|подтвердите, что вы|access denied/i.test(document.title+' '+text(document.querySelector('h1'))) ||
    [403,429,439].includes(performance.getEntriesByType('navigation')[0]?.responseStatus);
  const guard = () => {
    if (blocked()) throw Error('ACCESS_STOP');
    if (!location.pathname.replace(/\/$/,'').endsWith('_'+job.quote.id)) throw Error('changed');
  };
  const enabled = n => n && !n.closest(':disabled,[aria-disabled=true],[data-disabled=true],[class*="disabled" i]') &&
    getComputedStyle(n).pointerEvents !== 'none';
  async function wait(fn,ms=3500) {
    const until=Date.now()+ms;
    do {guard();const n=fn();if(n) return n; await pause(250);} while(Date.now()<until);
  }
  async function tap(n) {
    guard();
    if (!enabled(n) || n.closest('a,button[type=submit],form button:not([type]),[data-marker="str/item-booking-button"]') ||
        n.matches('input[type=submit],input[type=image]') ||
        /забронировать|оплатить|отправить|позвонить|написать|оформить|подать заявку|перейти к|подтвердить бронь/i.test(text(n)+' '+n.getAttribute('aria-label'))) throw Error('unsafe');
    n.click();
    await pause(400);
  }
  const short = re => all('button,[role=button],span,div,label').find(n=>text(n).length<55 && re.test(text(n)));
  const months = 'январ февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(' ');
  function dateRe(iso,year=true) {
    const [y,m,d]=iso.split('-');
    const month=months[+m-1].slice(0,3);
    return new RegExp('(?:^|[^0-9])0?'+Number(d)+'(?:[.]'+m+'[.]'+y+'| +'+month+'[а-я.]*'+(year?'[, ]+'+y:'')+')(?![0-9])','i');
  }
  function day(iso) {
    const [y,m,d]=iso.split('-');
    const month=all('[data-marker="datepicker/calendar('+y+'-'+(Number(m)-1)+')"]')[0];
    if(month){
      const cell=all('[data-marker="datepicker/day('+Number(d)+')"]',month)[0];
      if(!cell) return null;
      const child=all('button,[role=button],span,div',cell).filter(v=>text(v)===String(Number(d)));
      return child.find(v=>v.matches('button,[role=button]')) || child.at(-1) || cell;
    }
    const tagged=elements().find(n=>[n.getAttribute('data-date'),marker(n),n.getAttribute('aria-label')].some(s=>s && (s.includes(iso)||dateRe(iso).test(s))) && text(n).length<40);
    if(tagged) return tagged;
    const heading=short(new RegExp('^'+months[+m-1].slice(0,3)+'[а-я]*[ ,]+'+y+'(?: г[.]?)?$','i'));
    for(let root=heading?.parentElement; root && text(root).length<2500;root=root.parentElement) {
      const nodes=all('button,td,[role=gridcell],[data-marker],span,div',root).filter(n=>new RegExp('^0?'+Number(d)+'($| )').test(text(n)) && text(n).length<20);
      if(nodes.length) return nodes.find(n=>n.matches('button,td,[role=gridcell]')) || nodes.at(-1);
    }
  }
  const box=()=>document.querySelector('[data-marker="str-booking-widget"]');
  const inside=()=>box()?all('button,input,[role=button],[data-marker],[aria-label],[role=gridcell],td,[class*="date" i],[class*="calendar" i]',box()):[];
  function dateInput(){
    const input=inside().find(n=>n.matches('input') && /заезд|выезд|дата|прибытие|отъезд|даты/i.test(n.placeholder+' '+n.getAttribute('aria-label')));
    if(input) return input;
    return inside().find(n=>/даты|заезд|выезд|прибытие|выберите дату|check.in|date.?range|calendar/i.test([n.placeholder,n.getAttribute('aria-label'),marker(n),text(n).length<42?text(n):''].join(' ')) && !/booking-button|guest/i.test(marker(n))) ||
      inside().find(n=>n.matches('input[readonly]') && !/guest/i.test(marker(n)));
  }
  const widget = () => elements().filter(n=>/booking|calendar|date-|guest|price|adult|check-in|check-out|rental/i.test(marker(n)) && !n.closest('[data-marker="item"]'));
  const info = () => [...new Set(widget().map(n=>text(n)).filter(s=>s.length<400 && /гост|взросл|ноч|заезд|выезд|янв|итого|стоимость|занят|недоступ/i.test(s)))].join(' | ');
  function selected(){
    const node=inside().find(n=>n.matches('input') && /заезд|выезд|дат/i.test(n.placeholder));
    return node?.value || '';
  }
  const guestCount=()=>{
    const match=(text(inside().find(n=>marker(n)==='guests-select-input')) || info()).match(/\b(\d{1,2})\s*(?:взросл|гост)/i);
    return match ? +match[1] : null;
  };
  async function select(){
    const done=()=>all('button').find(n=>/^(готово|применить|выбрать даты)$/i.test(text(n)) && n.closest('[role=dialog],[data-marker*="calendar"],[data-marker*="datepicker"],[data-marker*="guests"]'));
    if(box()){
      await wait(()=>inside().find(n=>marker(n)==='guests-select-input') && !all('[data-marker="str-full-period-price-skeleton"]').length,19000);
      await pause(900);
    }
    const guest=await wait(()=>inside().find(n=>marker(n)==='guests-select-input') || widget().find(n=>/guest|adult/i.test(marker(n)) && text(n).length<60) || short(/^\d+ (гост|взросл)/i));
    if(guestCount()!==guests){
      if(!guest) throw Error('guests_missing');
      await tap(guest);
      const counter=()=>{
        const step=all('[data-marker="guest-stepper"]')[0];
        if(step){
          const field=step.querySelector('[data-marker="guest-stepper/input"]');
          const val=field?.value || text(field);
          const buttons=['prev','next'].map(k=>step.querySelector('[data-marker="guest-stepper/'+k+'"]'));
          if(/^\d+$/.test(val) && buttons.every(Boolean)) return {count:Number(val),buttons};
        }
        let root=short(/^взрослые$/i) || widget().find(n=>/adult/i.test(marker(n)));
        for(;root && text(root).length<180;root=root.parentElement){
          const buttons=all('button,[role=button]',root);
          const digit=all('span,div',root).find(e=>/^\d{1,2}$/.test(text(e)));
          const val=(digit?text(digit):text(root)).match(/(?:^|\s|−|-)(\d{1,2})(?=\s|\+|$)/);
          const input=all('input[type=number]',root)[0];
          if(buttons.length===2 && (val || input)) return {count:input?Number(input.value):+val[1],buttons};
        }
      };
      for(let j=0;j<30;j++){
        const c=await wait(counter,4500);
        if(!c) throw Error('counter_missing');
        if(c.count===guests) break;
        const btn=c.buttons[c.count<guests?1:0];
        if(!enabled(btn)) throw Error('guest_limit');
        await tap(btn);
        if(counter()?.count!==c.count+Math.sign(guests-c.count)) throw Error('counter_unconfirmed');
      }
      if(done()) await tap(done());
      else if(counter() && marker(guest)==='guests-select-input') await tap(guest);
    }
    await pause(1400);
    const opener = await wait(()=>dateInput() || widget().find(n=>/date|check-in|calendar/i.test(marker(n)) && /заезд|выезд|выберите даты|укажите даты/i.test(text(n)) && text(n).length<60) ||
      short(/^(заезд|выберите даты|укажите даты|даты поездки|заезд — выезд)$/i),8000);
    if(!day(start) && opener) await tap(opener);
    for(const [iso,label] of [[start,'arrival'],[end,'departure']]){
      let n=await wait(()=>day(iso));
      if(!n && label==='arrival'){
        const next=elements().find(e=>/следующий месяц/i.test(e.getAttribute('aria-label')||'') || /calendar.*next/i.test(marker(e)));
        if(next){await tap(next);n=await wait(()=>day(iso));}
      }
      if(!n) throw Error(label+'_missing');
      if(!enabled(n)) throw Error(label+'_disabled');
      await tap(n);
      const warning=all('[role=alert],[role=tooltip],[data-marker*="datepicker"]').map(text)
        .find(v=>v.length<180 && /минимум|минимальный срок|нельзя выбрать|не менее|от \d+ (ноч|сут)|недоступн/i.test(v));
      if(warning) return {status:'restricted',warning};
      if(label==='departure' && marker(n)==='datepicker/content' &&
          getComputedStyle(n).cursor!=='pointer' && !selected()) throw Error('departure_disabled');
    }
    if(done()) await tap(done());
    await pause(2200);
    function readTotal(){
      const s=(box()?text(box()).split('Выгоднее')[0]:info())+' '+inside().filter(n=>n.matches('input') && /заезд|выезд|дата|прибытие|отъезд|даты/i.test(n.placeholder)).map(n=>n.value).join(' ');
      const field=selected() || s;
      if(box() && !selected()) return null;
      if(box() && /реб[её]нок|детей|реб[её]нка/i.test(text(inside().find(n=>marker(n)==='guests-select-input')))) return null;
      const compact=start.slice(0,7)===end.slice(0,7) && new RegExp('(?:^|[^0-9])0?'+Number(start.slice(-2))+' *[–—-] *0?'+Number(end.slice(-2))+' +'+months[Number(end.slice(5,7))-1].slice(0,3),'i').test(field);
      if((!compact && (!dateRe(start,false).test(field)||!dateRe(end,false).test(field)))||guestCount()!==guests) return null;
      const amounts = [...s.matchAll(/(?:итого|всего к оплате|стоимость за весь срок)[: ]+([\d\s]+)\s*₽/gi)].map(m=>Number(m[1].replace(/\s/g,'')));
      return new Set(amounts).size===1 ? amounts[0] : null;
    };
    const value=await wait(readTotal);
    await pause(700);
    guard();
    if(!value || readTotal()!==value) throw Error('total_unconfirmed');
    return {status:'quoted',total:value,readTotal};
  }
  try {
    const result=await select();
    if(result.status!=='quoted') return result;
    const {total,readTotal}=result;
    const title=text(document.querySelector('h1')).slice(0,120);
    const original=location.href;
    const target=()=>{
      const root=box();
      if(!root || !title || location.href!==original || text(document.querySelector('h1')).slice(0,120)!==title ||
        /мгновенн|оплатить|спишется|списание|автоброн/i.test(text(root))) return null;
      const buttons=all('button',root).filter(b=>text(b)==='Отправить заявку' &&
        !b.closest('a,form') && enabled(b));
      return buttons.length===1 ? buttons[0] : null;
    };
    const button=target();
    if(!job.readOnly && button && Number.isSafeInteger(total) && total>0){
      const fingerprint=text(box());
      const expires=Date.now()+60000;
      let used=false;
      globalThis.av1t0Confirm=()=>{
        if(used) return false;
        used=true;
        guard();
        if(Date.now()>expires || target()!==button || readTotal()!==total ||
          text(box())!==fingerprint || document.visibilityState!=='visible') return false;
        button.click();
        return true;
      };
    }
    return {status:'quoted',title,total,canSend:Boolean(button)};
  } catch(e){
    return {status:e.message};
  }
}
