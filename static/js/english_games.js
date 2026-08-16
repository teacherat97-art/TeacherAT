(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const catalogNode = $("gameCatalog");
  if (!catalogNode) return;
  let catalog = { lessons: [] };
  try { catalog = JSON.parse(catalogNode.textContent || "{}"); } catch (_) {}
  const select = $("lessonSelect"), modes = $("gameModes"), info = $("lessonInfo"), title = $("gameTitle"), instruction = $("gameInstruction"), area = $("playArea"), feedback = $("feedback"), next = $("next");
  let lesson = null, definition = null, score = 0, index = 0, rounds = [], locked = false;

  const shuffle = (arr) => [...(arr || [])].sort(() => Math.random() - 0.5);
  const latin = (s) => /[A-Za-z]/.test(String(s || ""));
  const speak = (s) => window.teacherATSpeak && window.teacherATSpeak(String(s || ""));
  const typeOf = (d) => String((d && (d.type || d.game_type || d.game)) || "activity").toLowerCase();
  const gameName = (d) => d.title_ar || d.title || d.game_title || d.name || typeOf(d).replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
  const setScore = () => { $("score").textContent = String(score); };
  const setProgress = (i, total) => { $("counter").textContent = String(total ? Math.min(i + 1, total) : 0); $("total").textContent = String(total || 0); };
  const clear = () => { area.innerHTML = ""; feedback.textContent = ""; next.classList.add("hidden"); locked = false; };
  const button = (text, cls = "g-option") => { const b = document.createElement("button"); b.type = "button"; b.className = cls; b.textContent = String(text); if (latin(text)) b.dataset.speakEn = String(text); return b; };
  const correct = (message = "✅ أحسنت!") => { score += 10; setScore(); feedback.textContent = message; };
  const wrong = (answer) => { feedback.textContent = answer !== undefined && answer !== "" ? `❌ الإجابة الصحيحة: ${Array.isArray(answer) ? answer.join(" ") : answer}` : "❌ حاول مرة أخرى."; };
  const finish = () => { clear(); title.textContent = "أحسنت! انتهت اللعبة 🎉"; instruction.textContent = ""; area.innerHTML = `<p>نتيجتك: <b>${score}</b> نقطة.</p>`; setProgress(0, 0); };

  function normalizedDefs(l) {
    let defs = Array.isArray(l.game_definitions) ? l.game_definitions.filter(Boolean).map(x => typeof x === "string" ? {type:x} : x) : [];
    if (!defs.length) defs = [
      {type:"meaning_match", title_ar:"مطابقة الكلمات", data_source:"vocabulary"},
      {type:"multiple_choice", title_ar:"اختيار سريع", data_source:"multiple_choice"},
      {type:"listen_and_choose", title_ar:"استمع واختر", data_source:"vocabulary", audio_required:true},
      {type:"word_scramble", title_ar:"رتب الكلمة", data_source:"vocabulary"}
    ];
    return defs;
  }

  (catalog.lessons || []).forEach((l, i) => { const o = document.createElement("option"); o.value = String(i); o.textContent = `${l.unit_title_en ? l.unit_title_en + " — " : ""}${l.title_en || l.title_ar || l.lesson_id}`; select.appendChild(o); });

  function chooseLesson() {
    lesson = (catalog.lessons || [])[Number(select.value) || 0] || null;
    info.textContent = lesson ? (lesson.title_ar || lesson.title_en || "") : "لا يوجد محتوى";
    modes.innerHTML = "";
    if (!lesson) { title.textContent = "لا توجد دروس مبرمجة."; return; }
    const defs = normalizedDefs(lesson);
    defs.forEach((d, i) => { const b = button(`🎮 ${gameName(d)}`, "g-mode"); b.addEventListener("click", () => { modes.querySelectorAll(".g-mode").forEach(x => x.classList.remove("active")); b.classList.add("active"); startGame(d); }); modes.appendChild(b); if (i === 0) setTimeout(() => b.click(), 0); });
  }

  function sourceQuestions(d) {
    let q = [];
    if (Array.isArray(d.questions)) q.push(...d.questions);
    if (Array.isArray(d.rounds)) q.push(...d.rounds);
    if (Array.isArray(d.levels)) d.levels.forEach(level => { if (Array.isArray(level.questions)) q.push(...level.questions); if (Array.isArray(level.rounds)) q.push(...level.rounds); });
    if (!q.length && String(d.data_source || "").includes("multiple_choice")) q = lesson.multiple_choice || [];
    if (!q.length) q = lesson.multiple_choice || [];
    return q;
  }

  function startGame(d) {
    definition = d; score = 0; index = 0; rounds = []; setScore(); clear();
    title.textContent = gameName(d); instruction.textContent = d.instruction_ar || d.instruction || d.rule || "";
    const t = typeOf(d);
    if (t.includes("alphabet_order")) return renderAlphabetOrder(d);
    if (t.includes("capital_small")) return renderAlphabetCaseMemory(d);
    if (t.includes("vowel_consonant")) return renderAlphabetSort(d);
    if (t.includes("listen_and_catch_letter")) return renderAlphabetListen(d);
    if (t.includes("missing_letter")) return renderMissingLetter(d);
    if (t.includes("letter_word_match")) return renderLetterWord(d);
    if (t.includes("alphabet_speed")) return renderAlphabetSpeed(d);
    if (t.includes("memory")) return renderMemory(d);
    if (t.includes("match") && !t.includes("picture") && !t.includes("choice")) return renderMatch(d);
    if (t.includes("sort") || t.includes("classif") || t.includes("basket") || d.buckets || d.baskets || d.categories || d.groups) return renderSort(d);
    if (t.includes("true_false") || t.includes("truefalse")) return renderTrueFalse(d);
    if (t.includes("listen") || d.audio_required) return renderListen(d);
    if (t.includes("order") || t.includes("builder") || t.includes("sequence") || (Array.isArray(d.rounds) && d.rounds.some(r => r.tokens))) return renderOrder(d);
    if (t.includes("missing") || t.includes("unscram") || t.includes("spelling") || t.includes("word_builder") || t.includes("letter")) return renderSpelling(d);
    if (t.includes("writing") || t.includes("trace") || t.includes("copy") || t.includes("checklist") || t.includes("table") || t === "activity") return renderPractice(d);
    if (t.includes("choice") || t.includes("quiz") || t.includes("mcq") || t.includes("odd") || t.includes("guess") || t.includes("picture")) return renderChoice(d);
    // Structural fallback: never leave a final definition unusable.
    if (d.pairs) return renderMatch(d);
    if (d.items && (d.categories || d.answers)) return renderSort(d);
    if (d.rounds) return renderChoice(d);
    return renderChoice(d);
  }

  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");
  function alphabetRange(d) {
    const raw = Array.isArray(d.levels) && d.levels.length ? String(d.levels[0]) : "A-Z";
    const m = raw.match(/^([A-Z])-([A-Z])$/i);
    if (!m) return alphabet;
    const a = alphabet.indexOf(m[1].toUpperCase()), b = alphabet.indexOf(m[2].toUpperCase());
    return a >= 0 && b >= a ? alphabet.slice(a, b + 1) : alphabet;
  }
  function renderAlphabetOrder(d) {
    const letters = alphabetRange(d); rounds=[{tokens:letters,answer:letters}]; index=0;
    instruction.textContent = instruction.textContent || "رتّب الحروف بالترتيب الأبجدي الصحيح."; return drawOrder();
  }
  function renderAlphabetCaseMemory(d) {
    const letters=shuffle(alphabet).slice(0,8); d={...d,pairs:letters.map(x=>[x,x.toLowerCase()])};
    instruction.textContent=instruction.textContent||"طابق الحرف الكبير بالحرف الصغير."; return renderMemory(d);
  }
  function renderAlphabetSort(d) {
    const vowels=new Set(["A","E","I","O","U"]), items=shuffle(alphabet).slice(0,18), answers={};
    items.forEach(x=>answers[x]=vowels.has(x)?"Vowel":"Consonant");
    return renderSort({...d,categories:["Vowel","Consonant"],items,answers});
  }
  function renderAlphabetListen(d) {
    const letters=shuffle(alphabet).slice(0,10);
    rounds=letters.map(x=>({audio:x,answer:x,options:shuffle([x,...shuffle(alphabet.filter(y=>y!==x)).slice(0,3)])})); index=0; return drawListen();
  }
  function renderMissingLetter(d) {
    const starts=shuffle(alphabet.slice(0,24)).slice(0,10);
    rounds=starts.map(x=>{const i=alphabet.indexOf(x);const ans=alphabet[i+1];return {prompt:`${x}  _  ${alphabet[i+2]}`,answer:ans};}); index=0; return drawSpelling();
  }
  function renderLetterWord(d) {
    const examples={A:"Apple",B:"Ball",C:"Cat",D:"Dog",E:"Egg",F:"Fish",G:"Goat",H:"Hat",I:"Ice",J:"Jam",K:"Kiwi",L:"Lamp",M:"Moon",N:"Nose",O:"Orange",P:"Pen",Q:"Queen",R:"Rabbit",S:"Sun",T:"Toy",U:"Umbrella",V:"Van",W:"Watch",X:"X-ray",Y:"Yo-yo",Z:"Zebra"};
    const letters=shuffle(alphabet).slice(0,10); d={...d,pairs:letters.map(x=>[x,examples[x]])}; return renderMatch(d);
  }
  function renderAlphabetSpeed(d) {
    const letters=shuffle(alphabet).slice(0,10);
    rounds=letters.map(x=>{const i=alphabet.indexOf(x);const answer=i<25?alphabet[i+1]:alphabet[i-1];const prompt=i<25?`What comes after ${x}?`:`What comes before ${x}?`;return {prompt,answer,options:shuffle([answer,...shuffle(alphabet.filter(y=>y!==answer)).slice(0,3)])}}); index=0; return drawChoice();
  }

  function renderChoice(d) {
    rounds = sourceQuestions(d);
    if (!rounds.length && (lesson.vocabulary || []).length) {
      const vocab = lesson.vocabulary.filter(x => x.en && x.ar);
      rounds = shuffle(vocab).slice(0, 10).map(x => ({prompt_ar:`ما معنى ${x.en}؟`, options:shuffle([x.ar, ...shuffle(vocab.filter(y=>y.ar!==x.ar)).slice(0,3).map(y=>y.ar)]), answer:x.ar}));
    }
    if (!rounds.length) return renderPractice(d);
    drawChoice();
  }
  function drawChoice() {
    clear(); setProgress(index, rounds.length); if (index >= rounds.length) return finish();
    const r = rounds[index] || {}; const q = r.prompt_ar || r.question_ar || r.prompt || r.question || r.q || r.clue || r.sentence_en || "اختر الإجابة الصحيحة.";
    const answer = r.answer ?? r.correct ?? r.correct_answer ?? r.target;
    let opts = r.options || r.choices || r.answers || [];
    if (!Array.isArray(opts)) opts = Object.values(opts || {});
    if (!opts.length && answer !== undefined) opts = [answer, ...shuffle((lesson.vocabulary||[]).map(x=>x.en).filter(x=>x && x!==answer)).slice(0,3)];
    const qEl=document.createElement("p"); qEl.textContent=String(q); if(latin(q))qEl.dataset.speakEn=String(q); area.appendChild(qEl);
    const box=document.createElement("div"); box.className="g-options"; area.appendChild(box);
    shuffle(opts).forEach(v=>{const b=button(typeof v==='object'?(v.text||v.label||JSON.stringify(v)):v);b.onclick=()=>{if(locked)return;locked=true;const val=typeof v==='object'?(v.value??v.text??v.label):v;const ok=String(val).toLowerCase()===String(answer).toLowerCase();if(ok)correct();else wrong(answer);next.classList.remove("hidden")};box.appendChild(b)});
    next.onclick=()=>{index++;drawChoice()};
  }

  function pairData(d) {
    let p = d.pairs || [];
    if (p.length && Array.isArray(p[0])) return p.map((x,i)=>({id:i,left:x[0],right:x[1]}));
    if (p.length && typeof p[0] === "object") return p.map((x,i)=>({id:i,left:x.left||x.en||x.question||x.a||x.front||x.word||x[0],right:x.right||x.ar||x.answer||x.b||x.back||x.meaning||x[1]})).filter(x=>x.left!==undefined&&x.right!==undefined);
    const base=(lesson.matching&&lesson.matching.length?lesson.matching:lesson.vocabulary)||[];
    return base.map((x,i)=>({id:i,left:x.en||x.left||x.word_en,right:x.ar||x.right||x.meaning_ar})).filter(x=>x.left&&x.right).slice(0,8);
  }
  function renderMatch(d) {
    clear(); const p=shuffle(pairData(d)).slice(0, Number(d.round_size)||8); if(p.length<2)return renderPractice(d); setProgress(0,p.length); instruction.textContent=instruction.textContent||"طابق كل عنصر بما يناسبه.";
    area.innerHTML='<div class="match-cols"><div class="match-col" id="matchLeft"></div><div class="match-col" id="matchRight"></div></div>';let chosen=null,done=0;
    const left=shuffle(p.map(x=>({id:x.id,t:x.left}))), right=shuffle(p.map(x=>({id:x.id,t:x.right})));
    const add=(col,x,side)=>{const b=button(x.t,"g-token");b.onclick=()=>{if(b.disabled)return;if(side==='l'){area.querySelectorAll('#matchLeft .selected').forEach(z=>z.classList.remove('selected'));b.classList.add('selected');chosen={id:x.id,b}}else if(chosen){if(chosen.id===x.id){chosen.b.disabled=true;b.disabled=true;chosen.b.classList.remove('selected');correct();done++;setProgress(done-1,p.length);chosen=null;if(done===p.length)setTimeout(finish,500)}else{feedback.textContent='❌ حاول مرة أخرى.';chosen.b.classList.remove('selected');chosen=null}}};col.appendChild(b)};
    left.forEach(x=>add($("matchLeft"),x,'l'));right.forEach(x=>add($("matchRight"),x,'r'));
  }

  function renderMemory(d) {
    clear(); const p=shuffle(pairData(d)).slice(0, Number(d.round_size)||6); if(p.length<2)return renderPractice(d); setProgress(0,p.length); instruction.textContent=instruction.textContent||"اكشف البطاقات وابحث عن الأزواج.";
    const cards=shuffle(p.flatMap(x=>[{id:x.id,t:x.left},{id:x.id,t:x.right}]));const grid=document.createElement('div');grid.className='memory';area.appendChild(grid);let first=null,busy=false,done=0;
    cards.forEach(c=>{const b=button('؟','g-token');b.onclick=()=>{if(busy||b.disabled||b===first?.b)return;b.textContent=c.t;if(latin(c.t))b.dataset.speakEn=c.t;if(!first){first={...c,b}}else if(first.id===c.id){first.b.disabled=true;b.disabled=true;correct();done++;setProgress(done-1,p.length);first=null;if(done===p.length)setTimeout(finish,500)}else{busy=true;const prev=first.b;first=null;setTimeout(()=>{prev.textContent='؟';b.textContent='؟';delete prev.dataset.speakEn;delete b.dataset.speakEn;busy=false},650)}};grid.appendChild(b)});
  }

  function sortSpec(d) {
    if (d.groups && typeof d.groups === 'object') { const answers={}; const items=[]; Object.entries(d.groups).forEach(([cat,arr])=>(arr||[]).forEach(v=>{items.push(v);answers[String(v)]=cat})); return {cats:Object.keys(d.groups),items,answers}; }
    const cats=d.buckets||d.baskets||d.categories||[]; const answers={...(d.answers||{})}; let items=d.items||[];
    if (items.length && typeof items[0]==='object') { items=items.map(x=>{const text=x.text||x.item||x.word||x.value;answers[String(text)]=x.category||x.bucket||x.group||answers[String(text)];return text}); }
    return {cats:Array.isArray(cats)?cats:Object.keys(cats||{}),items,answers};
  }
  function renderSort(d) {
    clear(); const s=sortSpec(d); if(!s.cats.length||!s.items.length)return renderPractice(d);let pos=0;rounds=shuffle(s.items);setProgress(0,rounds.length);
    const buckets=document.createElement('div');buckets.className='g-buckets';area.appendChild(buckets);const prompt=document.createElement('div');prompt.className='g-item-list';area.prepend(prompt);
    s.cats.forEach(cat=>{const box=document.createElement('div');box.className='g-bucket';box.innerHTML=`<h3>${cat}</h3>`;const drop=button(`ضع هنا: ${cat}`,'g-token');drop.onclick=()=>answer(cat);box.appendChild(drop);buckets.appendChild(box)});
    function draw(){prompt.innerHTML='';if(pos>=rounds.length)return finish();setProgress(pos,rounds.length);const item=rounds[pos];const p=document.createElement('h3');p.textContent=String(item);if(latin(item))p.dataset.speakEn=String(item);prompt.appendChild(p)}
    function answer(cat){const item=rounds[pos];let expected=s.answers[String(item)];if(expected===undefined && d.categories && typeof d.categories==='object')expected=d.categories[item];if(String(expected)===String(cat)){correct();pos++;setTimeout(draw,250)}else wrong(expected)}draw();
  }

  function renderTrueFalse(d) {
    rounds = sourceQuestions(d);
    if(!rounds.length) rounds=(lesson.true_false||[]).map(x=>({prompt_ar:x.question||x.sentence_en,sentence_en:x.sentence_en,answer:!!x.answer}));
    if(!rounds.length)return renderChoice(d);index=0;drawTF();
  }
  function drawTF(){clear();if(index>=rounds.length)return finish();setProgress(index,rounds.length);const r=rounds[index];const text=r.prompt_ar||r.question_ar||r.sentence_en||r.prompt||r.question||'اقرأ ثم اختر صح أو خطأ.';const p=document.createElement('p');p.textContent=text;if(latin(text))p.dataset.speakEn=text;area.appendChild(p);const box=document.createElement('div');box.className='g-options';area.appendChild(box);[['True','صح',true],['False','خطأ',false]].forEach(([en,ar,val])=>{const b=button(`${ar} — ${en}`);b.onclick=()=>{if(locked)return;locked=true;const expected=(typeof r.answer==='string')?r.answer.toLowerCase()==='true':Boolean(r.answer);if(val===expected)correct();else wrong(expected?'True':'False');next.classList.remove('hidden')};box.appendChild(b)});next.onclick=()=>{index++;drawTF()}}

  function listenRounds(d){let r=sourceQuestions(d);if(r.length)return r;return shuffle((lesson.vocabulary||[]).filter(x=>x.en)).slice(0,Number(d.round_size)||10).map(x=>({audio:x.en,answer:x.en}));}
  function renderListen(d){rounds=listenRounds(d);if(!rounds.length)return renderPractice(d);index=0;drawListen();}
  function drawListen(){clear();if(index>=rounds.length)return finish();setProgress(index,rounds.length);const r=rounds[index];const heard=r.audio?.text_en||r.audio||r.text_en||r.word||r.answer;const answer=r.answer||r.correct||heard;let opts=r.options||r.choices||[];if(!opts.length)opts=[answer,...shuffle((lesson.vocabulary||[]).map(x=>x.en).filter(x=>x&&x!==answer)).slice(0,3)];const hear=button('🔊 استمع','btn ghost');hear.onclick=(ev)=>{ev.stopPropagation();speak(heard)};area.appendChild(hear);const box=document.createElement('div');box.className='g-options';area.appendChild(box);shuffle(opts).forEach(v=>{const b=button(v);b.onclick=()=>{if(locked)return;locked=true;if(String(v).toLowerCase()===String(answer).toLowerCase())correct();else wrong(answer);next.classList.remove('hidden')};box.appendChild(b)});speak(heard);next.onclick=()=>{index++;drawListen()}}

  function orderRounds(d){let r=d.rounds||[];if(r.length)return r;if(d.items&&d.answer_order){const expected=d.answer_order.map(i=>d.items[i]);return [{tokens:d.items,answer:expected}]};if(d.sentences)return [{tokens:d.sentences,answer:d.sentences}];return [];}
  function renderOrder(d){rounds=orderRounds(d);if(!rounds.length)return renderPractice(d);index=0;drawOrder();}
  function drawOrder(){clear();if(index>=rounds.length)return finish();setProgress(index,rounds.length);const r=rounds[index];let tokens=r.tokens||r.items||r.words||[];let answer=r.answer||r.correct_order||r.answer_order||[];if(typeof answer==='string')answer=answer.split(/\s+/);if(Array.isArray(answer)&&answer.length&&typeof answer[0]==='number'&&r.items)answer=answer.map(i=>r.items[i]);const bank=document.createElement('div');bank.className='g-item-list';const zone=document.createElement('div');zone.className='g-order-zone';area.append(bank,zone);let selected=[];shuffle(tokens).forEach(tok=>{const b=button(tok,'g-token');b.onclick=()=>{if(b.disabled)return;b.disabled=true;selected.push(tok);const z=button(tok,'g-token');z.onclick=()=>{};zone.appendChild(z)};bank.appendChild(b)});const check=button('تحقق','btn primary');check.onclick=()=>{const exp=Array.isArray(answer)?answer.join(' '):String(answer);const got=selected.join(' ');if(got.trim().toLowerCase()===exp.trim().toLowerCase()){correct();index++;setTimeout(drawOrder,350)}else{wrong(exp);selected=[];setTimeout(drawOrder,650)}};area.appendChild(check)}

  function spellingRounds(d){let r=d.rounds||d.questions||[];if(r.length)return r;const vocab=shuffle((lesson.vocabulary||[]).filter(x=>x.en&&x.en.replace(/\s/g,'').length>=3)).slice(0,Number(d.round_size)||8);return vocab.map(x=>({answer:x.en,prompt:shuffle(x.en.replace(/\s/g,'').split('')).join('  '),meaning:x.ar}));}
  function renderSpelling(d){rounds=spellingRounds(d);if(!rounds.length)return renderPractice(d);index=0;drawSpelling();}
  function drawSpelling(){clear();if(index>=rounds.length)return finish();setProgress(index,rounds.length);const r=rounds[index];const answer=Array.isArray(r.answer)?r.answer.join(''):String(r.answer||r.word||r.correct||'');const prompt=r.prompt||r.pattern||r.scrambled||shuffle(answer.replace(/\s/g,'').split('')).join('  ');const p=document.createElement('h3');p.textContent=String(prompt);if(latin(prompt))p.dataset.speakEn=String(prompt).replaceAll('_','');area.appendChild(p);if(r.meaning){const m=document.createElement('p');m.textContent=`المعنى: ${r.meaning}`;area.appendChild(m)}const input=document.createElement('input');input.className='text-answer';input.dir='ltr';input.placeholder='اكتب الإجابة';const check=button('تحقق','btn primary');check.onclick=()=>{if(input.value.trim().toLowerCase()===answer.trim().toLowerCase()){correct();index++;setTimeout(drawSpelling,300)}else wrong(answer)};area.append(input,check)}

  function renderPractice(d){clear();setProgress(0,1);const wrap=document.createElement('div');wrap.className='g-practice';const data=d.data||d.answers||d.fields||d.model||d.note_ar||d.rule||null;let html='';if(typeof data==='string')html=`<p>${data}</p>`;else if(data&&typeof data==='object')html='<table>'+Object.entries(data).map(([k,v])=>`<tr><th>${k}</th><td>${Array.isArray(v)?v.join(', '):String(v)}</td></tr>`).join('')+'</table>';else html='<p>نفّذ النشاط باستعمال مفردات وجمل هذا الدرس. يمكنك الضغط على الكلمات الإنجليزية لسماعها.</p>';wrap.innerHTML=html;area.appendChild(wrap);const complete=button('أكملت النشاط ✓','btn primary');complete.onclick=()=>{correct('✅ تم إنجاز النشاط.');setTimeout(finish,500)};area.appendChild(complete)}

  select.addEventListener("change", chooseLesson);
  if ((catalog.lessons || []).length) chooseLesson(); else { title.textContent = "لا توجد دروس مبرمجة لهذا المستوى بعد."; area.innerHTML = ""; }
})();
