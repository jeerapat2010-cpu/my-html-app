/* SoundSpa service worker (v3.0) — เก็บไฟล์แอปและเสียงจริงไว้ใช้ออฟไลน์ */
const V='soundspa-v3.0';
const PRE=['SoundSpa.html','soundspa.webmanifest','images/apps/soundspa-192.png','images/apps/soundspa-512.png',
  'audio/soundspa/rain.mp3','audio/soundspa/gutter.mp3','audio/soundspa/storm.mp3','audio/soundspa/river.mp3','audio/soundspa/birds.mp3','audio/soundspa/crickets.mp3','audio/soundspa/cicada.mp3'];
self.addEventListener('install',e=>{ e.waitUntil(caches.open(V).then(c=>Promise.all(PRE.map(u=>c.add(u).catch(()=>{})))).then(()=>self.skipWaiting())); });
self.addEventListener('activate',e=>{ e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k.startsWith('soundspa-')&&k!==V).map(k=>caches.delete(k)))).then(()=>self.clients.claim())); });
self.addEventListener('fetch',e=>{
  const r=e.request; if(r.method!=='GET') return; const u=new URL(r.url);
  const font=u.hostname==='fonts.googleapis.com'||u.hostname==='fonts.gstatic.com';
  const own=u.origin===location.origin&&(/\/SoundSpa\.html$/.test(u.pathname)||/\/audio\/soundspa\//.test(u.pathname)||/\/images\/apps\/soundspa/.test(u.pathname)||/soundspa\.webmanifest$/.test(u.pathname));
  if(!font&&!own) return;
  if(own&&/\.html$/.test(u.pathname)){ // network first, fall back to cache
    e.respondWith(fetch(r).then(res=>{ const cp=res.clone(); caches.open(V).then(c=>c.put(r,cp)); return res; }).catch(()=>caches.match(r,{ignoreSearch:true}))); return; }
  e.respondWith(caches.match(r).then(hit=>{ const net=fetch(r).then(res=>{ if(res&&(res.ok||res.type==='opaque')){ const cp=res.clone(); caches.open(V).then(c=>c.put(r,cp)); } return res; }).catch(()=>hit); return hit||net; }));
});
