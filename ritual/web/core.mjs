export function localDate(date=new Date()) {
  return [date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
}
export const normalizeSentence = value => String(value).toLowerCase().replace(/\s+/g,' ').trim();
export function loadRecords(storage,key) {
  try {
    const value=JSON.parse(storage.getItem(key)||'[]');
    return Array.isArray(value)?value.filter(r=>r&&typeof r.id==='string'&&typeof r.sentence==='string'&&typeof r.date==='string'):[];
  } catch {return [];}
}
export function saveRecords(storage,key,records) {
  try {storage.setItem(key,JSON.stringify(records));return true;}catch{return false;}
}
export function documentationCounts(records) {
  return {
    days:new Set(records.filter(r=>r.role==='self').map(r=>r.date)).size,
    classmates:new Set(records.filter(r=>r.role==='classmate'&&r.participant?.trim()).map(r=>r.participant.trim().toLowerCase())).size,
    received:new Set(records.filter(r=>r.role==='received'&&r.reader?.trim()).map(r=>r.reader.trim().toLowerCase())).size
  };
}
export async function requestReading(fetcher,payload,records,onRetry=()=>{},attempts=4) {
  for(let attempt=0;attempt<attempts;attempt++) {
    const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),135000);
    let res;
    try {
      res=await fetcher('/api/reading',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:controller.signal});
      const text=await res.text();
      if(!text.trim())throw Error('The server returned no response. Check that this page was opened from the running local server.');
      let data;try{data=JSON.parse(text);}catch{throw Error('The server returned an unexpected response. Please check the terminal.');}
      if(!res.ok)throw Error(data.error||'The reading could not be completed.');
      if(typeof data.sentence!=='string'||typeof data.raw!=='string'||!data.sentence.trim())throw Error('The model returned an incomplete reading.');
      if(!records.some(r=>normalizeSentence(r.sentence)===normalizeSentence(data.sentence)))return data;
      onRetry(attempt+1);
    } catch(e) {
      if(e.name==='AbortError')throw Error('The reading took too long. Please check the local server and try again.');
      if(e instanceof TypeError)throw Error('The local voice is disconnected. Keep START.command running, then reopen http://127.0.0.1:8766 in Chrome or Safari and try again.');
      throw e;
    } finally {clearTimeout(timeout);}
  }
  throw Error('The model repeated earlier readings four times. Try a different trace or return in a moment.');
}

export function chronologicalRecords(records) {
  return [...records].sort((a,b)=>b.date.localeCompare(a.date)||String(b.createdAt||'').localeCompare(String(a.createdAt||'')));
}
