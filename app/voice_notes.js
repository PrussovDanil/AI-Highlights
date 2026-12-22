;(() => {
 const clips=new Map(), download=document.querySelector('#bundle'), info=document.querySelector('#bundleStatus');
 let active=null, db=null, writing=0, exporting=false;
 const supported=!!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder);
 function refresh(){
   download.disabled=!!active || !!writing || exporting || !clips.size;
   download.textContent='Скачать оценки и голос ('+clips.size+')';
   for(const c of cards){
     const rec=c.querySelector('.record'), current=active?.card===c;
     rec.disabled=!supported || exporting || !!writing || (!!active && (!current || !active.ready));
     rec.textContent=current?(active.ready?'Остановить запись':'Подождите…'):
       (clips.has(c)?'Перезаписать':'Записать голос');
     rec.setAttribute('aria-pressed',String(current));
     for(const b of c.querySelectorAll('.attach,.remove')) b.disabled=!!active || !!writing || exporting;
   }
 }
 function message(c,text){c.querySelector('.voice [role=status]').textContent=text}
 function storage(c,method,blob){
   return new Promise((resolve,reject)=>{
     const tx=db.transaction('clips',method==='get'?'readonly':'readwrite');
     const store=tx.objectStore('clips'), id=key+'-'+c.dataset.id;
     const request=method==='put'?store.put(blob,id):store[method](id);
     tx.oncomplete=()=>resolve(request.result);
     tx.onabort=tx.onerror=()=>reject(tx.error);
   });
 }
 function display(c,blob){
   const audio=c.querySelector('audio');
   audio.pause();
   if(audio.src) URL.revokeObjectURL(audio.src);
   audio.removeAttribute('src');
   if(blob){clips.set(c,blob);audio.src=URL.createObjectURL(blob)}
   else clips.delete(c);
   audio.hidden=c.querySelector('.remove').hidden=!blob;
   if(blob)c.dataset.voice='saved';else delete c.dataset.voice;
   update();
   info.textContent='';
 }
 async function change(c,blob){
   if(blob && (!blob.size || blob.size>16*1024*1024)){
     message(c,'Пустой файл или больше 16 МБ. Выбери запись покороче.');return;
   }
   writing++;refresh();
   try {
     if(db) await storage(c,blob?'put':'delete',blob);
     display(c,blob);
     message(c,!blob?'Запись удалена.':db?'Черновик сохранён. Скачай оценки и голос внизу страницы.':
       'Хранилище недоступно. Скачай файл до закрытия страницы.');
   } catch {
     if(blob)display(c,blob);
     message(c,'Ошибка хранилища. Изменение не сохранено в браузере. Скачай файл до закрытия.');
   } finally {writing--;refresh()}
 }
 function pause(){document.querySelectorAll('video,audio').forEach(el=>el.pause())}
 function release(session){
   clearInterval(session.timer);
   session.stream?.getTracks().forEach(t=>t.stop());
   if(active===session)active=null;
   refresh();
 }
 function stop(){
   if(!active?.ready)return;
   active.ready=false;clearInterval(active.timer);refresh();
   if(active.rec.state!=='inactive')active.rec.stop();
 }
 async function record(c){
   if(active){if(active.card===c)stop();return}
   pause();
   const session=active={card:c,ready:false},parts=[];
   refresh();message(c,'Ожидаю доступ к микрофону…');
   try {
     session.stream=await navigator.mediaDevices.getUserMedia({audio:true});
     pause();
     const rec=session.rec=new MediaRecorder(session.stream,{audioBitsPerSecond:64000});
     rec.ondataavailable=e=>{if(e.data.size)parts.push(e.data)};
     rec.onerror=()=>{session.failed=true;release(session);message(c,'Ошибка записи. Попробуй выбрать аудиофайл.')};
     rec.onstop=()=>{
       release(session);
       if(!session.failed)change(c,new Blob(parts,{type:parts[0]?.type||rec.mimeType}));
     };
     rec.start();session.ready=true;refresh();
     const start=Date.now();
     const tick=()=>{
       const t=Math.floor((Date.now()-start)/1000);
       message(c,'Идёт запись · '+Math.floor(t/60)+':'+String(t%60).padStart(2,'0')+' из 10:00');
       if(t>=600)stop();
     };
     session.timer=setInterval(tick,500);tick();
   } catch {
     release(session);message(c,'Микрофон недоступен. Проверь разрешение браузера или выбери аудиофайл.');
   }
 }
 for(const c of cards){
   const file=c.querySelector('.voice input');
   c.querySelector('.record').onclick=()=>record(c);
   c.querySelector('.attach').onclick=()=>file.click();
   file.onchange=()=>{const blob=file.files[0];file.value='';if(blob)change(c,blob)};
   c.querySelector('.remove').onclick=()=>change(c,null);
   if(!supported)message(c,'Здесь запись недоступна. Можно выбрать готовый аудиофайл.');
 }
 document.addEventListener('play',e=>{
   if(active)e.target.pause();
   else document.querySelectorAll('video,audio').forEach(el=>{if(el!==e.target)el.pause()});
 },true);
 window.addEventListener('pagehide',stop);
 function encode(blob){
   return new Promise((resolve,reject)=>{
     const reader=new FileReader();
     reader.onload=()=>resolve(reader.result.split(',')[1]);
     reader.onerror=()=>reject(reader.error);reader.readAsDataURL(blob);
   });
 }
 download.onclick=async()=>{
   exporting=true;refresh();info.textContent='Собираю файл…';
   try{
     const data={version:1,selection:selectionHash,ratings:answer.value,clips:[]};
     for(const [card,blob] of clips)data.clips.push({id:Number(card.dataset.id),time:card.dataset.time,
       audio:await encode(blob)});
     const a=document.createElement('a');
     a.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));
     a.download=key.slice(0,18)+'-voice.json';document.body.append(a);a.click();a.remove();
     setTimeout(()=>URL.revokeObjectURL(a.href),60000);
     info.textContent='Прикрепи скачанный файл к сообщению. Он содержит голос и оценки.';
   }catch{info.textContent='Не удалось собрать файл. Не закрывай страницу, попробуй ещё раз.'}
   finally{exporting=false;refresh()}
 };
 async function restore(){
   writing++;refresh();
   try{
     db=await new Promise((ok,fail)=>{
       const req=indexedDB.open('ai-highlights-voice',1);
       req.onupgradeneeded=()=>req.result.createObjectStore('clips');
       req.onsuccess=()=>ok(req.result);req.onerror=req.onblocked=()=>fail();
     });
     for(const c of cards){
       const blob=await storage(c,'get');
       if(blob){display(c,blob);message(c,'Запись восстановлена из черновика.')}
     }
   }catch{info.textContent='Автосохранение голоса недоступно. Скачай файл до закрытия.'}
   finally{writing--;refresh()}
 }
 restore();
})();
