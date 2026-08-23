from __future__ import annotations
import json, re, sys, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
BASE=ROOT/'data'/'lesson_content'/'english'
GRADES=['3AP','4AP','5AP','1MS','2MS','3MS','4MS']
TOOL_MAP={'3AP':'grade3','4AP':'grade4','5AP':'grade5','1MS':'middle1','2MS':'middle2','3MS':'middle3'}
EXPECTED={'3AP':39,'4AP':62,'5AP':51,'1MS':32,'2MS':34,'3MS':25,'4MS':51}
errors=[]; warnings=[]; stats={}; allids=[]
tech=re.compile(r'^(?:text|prompt|speaker|meaning|title|lesson[_ ]?id|id|type|source note|tts design)\s*:',re.I)
allowed_blocks={'introduction','vocabulary','grammar','language_focus','structures','examples','reading','listening','dialogue','speaking','writing','phonics','pronunciation','handwriting','skills','note','table','mini_practice','summary'}
def err(g,lid,msg): errors.append(f'{g} {lid}: {msg}')
def norm(s): return re.sub(r'\s+',' ',re.sub(r'[^a-z0-9]+',' ',str(s or '').lower())).strip()
def walk_strings(obj,path=''):
    if isinstance(obj,dict):
        for k,v in obj.items(): yield from walk_strings(v,path+'/'+str(k))
    elif isinstance(obj,list):
        for i,v in enumerate(obj): yield from walk_strings(v,path+f'/{i}')
    elif isinstance(obj,str): yield path,obj

def tool_rows(g):
    src=TOOL_MAP[g]
    subj=json.load(open(ROOT/f'data/{src}/english/subject.json',encoding='utf-8'))
    rows=[]
    for t in subj.get('terms',[]):
        for f in sorted((ROOT/t['path']).glob('*.json')):
            u=json.load(open(f,encoding='utf-8'))
            for le in u.get('lessons',[]):
                rows.append((le.get('lesson_id'), le.get('lesson_title_en') or le.get('title_en') or '', t.get('term_id'), u.get('unit_id')))
    return rows

def count_game_defs(g):
    src=TOOL_MAP[g]
    d=json.load(open(ROOT/f'data/games/english/{src}/catalog.json',encoding='utf-8'))
    return sum(len(le.get('game_definitions') or []) for le in d.get('lessons',[]))

for g in GRADES:
    ip=BASE/g/'index.json'
    stats[g]={'expected':EXPECTED[g],'index_lessons':0,'created':0,'tool_links':0,'game_links':0,'missing_tool':0,'missing_games':0,'game_definitions':0}
    if not ip.exists(): errors.append(f'{g}: missing index'); continue
    try: idx=json.load(open(ip,encoding='utf-8'))
    except Exception as e: errors.append(f'{g}: index parse failed: {e}'); continue
    rows=[l for t in idx.get('terms',[]) for u in t.get('units',[]) for l in u.get('lessons',[])]
    stats[g]['index_lessons']=len(rows)
    if len(rows)!=EXPECTED[g]: errors.append(f'{g}: expected {EXPECTED[g]} lessons, index has {len(rows)}')
    ids=[r.get('lesson_id') for r in rows]
    if len(ids)!=len(set(ids)): errors.append(f'{g}: duplicate IDs in index')
    # unit-local ordering; 1MS contains Get Ready entries but still numeric rows in the index.
    for t in idx.get('terms',[]):
      for u in t.get('units',[]):
        nums=[x.get('lesson_number') for x in u.get('lessons',[])]
        if any(not isinstance(n,(int,float)) for n in nums): errors.append(f'{g} {u.get("unit_id")}: invalid lesson number')
        elif g!='1MS' and nums!=sorted(nums): errors.append(f'{g} {u.get("unit_id")}: non-monotonic lesson order')
    if g in TOOL_MAP:
        trs=tool_rows(g); tool_by_id={a:(b,c,d) for a,b,c,d in trs}
        games=json.load(open(ROOT/f'data/games/english/{TOOL_MAP[g]}/catalog.json',encoding='utf-8'))
        game_by_id={x.get('lesson_id'):x for x in games.get('lessons',[])}
        stats[g]['game_definitions']=count_game_defs(g)
    else:
        tool_by_id={}; game_by_id={}
    for row in rows:
      lid=row.get('lesson_id'); allids.append((g,lid)); p=BASE/g/'lessons'/f'{lid}.json'
      if not p.exists(): err(g,lid,'missing Lesson Content file'); continue
      try:d=json.load(open(p,encoding='utf-8'))
      except Exception as e: err(g,lid,'JSON parse failed: '+str(e)); continue
      stats[g]['created']+=1
      if d.get('schema_version')!='teacherat_lesson_content_v1' or d.get('resource_type')!='lesson_content': err(g,lid,'schema header invalid')
      c=d.get('curriculum') or {}; le=c.get('lesson') or {}; un=c.get('sequence_or_unit') or {}; te=c.get('term') or {}
      if c.get('level')!=g: err(g,lid,'wrong level')
      if le.get('id')!=lid: err(g,lid,'lesson ID mismatch')
      if not str(le.get('canonical_title') or '').strip(): err(g,lid,'missing canonical title')
      if norm(le.get('canonical_title'))!=norm(le.get('title')): err(g,lid,'title and canonical_title differ')
      if str(te.get('id')) not in {str(t.get('term_id')) for t in idx.get('terms',[])}: err(g,lid,'orphan term')
      blocks=d.get('content_blocks') or []
      if not blocks: err(g,lid,'empty content blocks')
      if not d.get('objectives'): warnings.append(f'{g} {lid}: no objectives')
      for b in blocks:
        bt=b.get('type')
        if not bt: err(g,lid,'block without type')
        elif bt not in allowed_blocks: err(g,lid,f'unsupported block type {bt}')
        if bt=='vocabulary':
          for v in b.get('items') or []:
            if not str(v.get('word') or '').strip(): err(g,lid,'vocabulary missing word')
            if not str(v.get('meaning_ar') or v.get('meaning_en') or '').strip(): err(g,lid,f'vocabulary missing meaning: {v.get("word")}')
            ar=str(v.get('meaning_ar') or '').strip(); word=str(v.get('word') or '').strip()
            if ar and re.search(r'[A-Za-z]',word) and norm(ar)==norm(word): err(g,lid,f'meaning_ar duplicates English word: {word}')
        if bt in {'reading','pronunciation','phonics','handwriting'} and not (b.get('text_en') or b.get('items')): err(g,lid,f'{bt} block has no visible content')
        if bt=='listening' and not (b.get('items') or b.get('text_en')): err(g,lid,'listening block has no audible content')
      for path,s in walk_strings(d):
        low=s.strip().lower()
        if low in {'null','undefined','[object object]'}: err(g,lid,f'raw technical value at {path}')
        # Only fields intended for speech are checked for technical labels.
        if ('speak' in path.lower() or path.endswith('/text_en')) and tech.match(s.strip()): err(g,lid,f'technical TTS prefix at {path}: {s[:50]}')
      links=d.get('lesson_links') or {}; tl=links.get('educational_tool') or {}; gl=links.get('educational_games') or {}
      if g=='4MS':
        if tl.get('available') or gl.get('available'): err(g,lid,'4MS has invented tool/game link')
        stats[g]['missing_tool']+=1; stats[g]['missing_games']+=1
      else:
        if tl.get('available') and lid in tool_by_id:
            stats[g]['tool_links']+=1
            tool_title=tool_by_id[lid][0]
            if norm(tool_title)!=norm(le.get('canonical_title')): err(g,lid,f'tool title mismatch: {tool_title!r} vs {le.get("canonical_title")!r}')
        else: stats[g]['missing_tool']+=1; err(g,lid,'broken/missing tool link')
        if gl.get('available') and lid in game_by_id:
            stats[g]['game_links']+=1
            game_title=game_by_id[lid].get('title_en') or ''
            if norm(game_title)!=norm(le.get('canonical_title')): err(g,lid,f'games title mismatch: {game_title!r} vs {le.get("canonical_title")!r}')
        else: stats[g]['missing_games']+=1; err(g,lid,'broken/missing games link')
if len(allids)!=len(set(allids)): errors.append('duplicate (grade, lesson_id) pairs')
# Guard known middle-school game totals against regression.
if stats['1MS']['game_definitions']!=231: errors.append(f'1MS game definition regression: {stats["1MS"]["game_definitions"]} != 231')
if stats['2MS']['game_definitions']!=200: errors.append(f'2MS game definition regression: {stats["2MS"]["game_definitions"]} != 200')
if stats['3MS']['game_definitions']!=154: errors.append(f'3MS game definition regression: {stats["3MS"]["game_definitions"]} != 154')
# Ensure all generated lesson files are indexed, no orphans.
for g in GRADES:
    idxp=BASE/g/'index.json'
    if not idxp.exists(): continue
    idx=json.load(open(idxp,encoding='utf-8'))
    indexed={l['lesson_id'] for t in idx.get('terms',[]) for u in t.get('units',[]) for l in u.get('lessons',[])}
    files={p.stem for p in (BASE/g/'lessons').glob('*.json')}
    extra=files-indexed; missing=indexed-files
    if extra: errors.append(f'{g}: orphan lesson files: {sorted(extra)[:8]}')
    if missing: errors.append(f'{g}: indexed lesson files missing: {sorted(missing)[:8]}')

# Extended student-visible quality validation added after the Lesson Content repair audit.
snake_visible=re.compile(r'^[A-Za-z]+(?:_[A-Za-z0-9]+)+$')
def visible_strings_in_block(b):
    for key in ('text_en','speak_text','subtitle','prompt_en','topic'):
        v=b.get(key)
        if isinstance(v,str):
            yield key,v
    for arrkey in ('items','rules','examples'):
        arr=b.get(arrkey)
        if isinstance(arr,list):
            for i,x in enumerate(arr):
                if not isinstance(x,dict): continue
                for key in ('text_en','text','speak_text','skill','instruction'):
                    v=x.get(key)
                    if isinstance(v,str):
                        yield f'{arrkey}[{i}].{key}',v

for g in GRADES:
    idx=json.load(open(BASE/g/'index.json',encoding='utf-8'))
    rows=[l for t in idx.get('terms',[]) for u in t.get('units',[]) for l in u.get('lessons',[])]
    for row in rows:
        lid=row.get('lesson_id')
        p=BASE/g/'lessons'/f'{lid}.json'
        if not p.exists(): continue
        d=json.load(open(p,encoding='utf-8'))
        title=str(((d.get('curriculum') or {}).get('lesson') or {}).get('canonical_title') or '')
        lowtitle=title.lower()
        blocks=d.get('content_blocks') or []
        types=[b.get('type') for b in blocks]
        if any(x in lowtitle for x in ('reading','i read','read and')) and 'reading' not in types:
            err(g,lid,'reading-focused lesson lacks reading block')
        if 'handwriting' in lowtitle and 'handwriting' not in types:
            err(g,lid,'handwriting lesson lacks handwriting block')
        if (lowtitle=='writing' or lowtitle.startswith('writing') or 'i write' in lowtitle or 'learn to write' in lowtitle) and 'writing' not in types:
            err(g,lid,'writing-focused lesson lacks writing block')
        if any(x in lowtitle for x in ('phonics','pronunciation','intonation','stress')) and not ({'phonics','pronunciation'} & set(types)):
            err(g,lid,'phonics/pronunciation lesson lacks focused block')
        # Student-visible technical enums and unclear internal values.
        for bi,b in enumerate(blocks):
            for key,val in visible_strings_in_block(b):
                if snake_visible.match(val.strip()):
                    err(g,lid,f'student-visible technical token at block {bi} {key}: {val}')
            if b.get('type')=='mini_practice':
                for qi,x in enumerate(b.get('items') or []):
                    if not isinstance(x,dict): continue
                    kind=x.get('kind')
                    ans=x.get('answer')
                    if kind=='choice':
                        opts=x.get('options') or []
                        display=[re.sub(r'\s+',' ',str(o).strip()) for o in opts]
                        if len(display)!=len(set(display)):
                            err(g,lid,f'duplicate visible options in mini practice item {qi}')
                        if ans not in opts:
                            err(g,lid,f'choice answer outside options in mini practice item {qi}')
                        folded=[o.casefold() for o in display]
                        if len(folded)!=len(set(folded)) and len(display)==len(set(display)):
                            if x.get('comparison_mode')!='exact':
                                err(g,lid,f'case/stress-sensitive choice lacks exact comparison in item {qi}')
                    if kind in {'fill','open_response'}:
                        if ans in (None,''):
                            err(g,lid,f'{kind} item {qi} missing answer')
                        accepted=x.get('accepted_answers') or []
                        if any(not str(a).strip() for a in accepted):
                            err(g,lid,f'{kind} item {qi} has empty accepted answer')
        # Fixed-number summary must match visible vocabulary count.
        vocab_count=sum(len(b.get('items') or []) for b in blocks if b.get('type')=='vocabulary')
        for b in blocks:
            if b.get('type')=='summary':
                for x in b.get('items') or []:
                    txt=str((x or {}).get('text') or '')
                    m=re.search(r'راجع\s+(\d+)\s+كلمات/عبارات',txt)
                    if m and int(m.group(1))!=vocab_count:
                        err(g,lid,f'summary vocabulary count {m.group(1)} != {vocab_count}')


# Final production guards: Section integrity, technical dotted paths, and ambiguous exact-visible sorting items.
for g in ('4AP','5AP'):
    idx=json.load(open(BASE/g/'index.json',encoding='utf-8'))
    for t in idx.get('terms',[]):
        for u in t.get('units',[]):
            if u.get('unit_id')=='preliminary': continue
            meta={}; nums={}
            for row in u.get('lessons') or []:
                sec=row.get('section')
                if not isinstance(sec,dict) or not str(sec.get('id') or '').strip():
                    errors.append(f'{g} {u.get("unit_id")} {row.get("lesson_id")}: missing section metadata'); continue
                sid=str(sec.get('id')); sig=(sec.get('order'),sec.get('title_en') or '',sec.get('title_ar') or '')
                if sid in meta and meta[sid]!=sig: errors.append(f'{g} {u.get("unit_id")}: inconsistent section metadata for {sid}')
                meta[sid]=sig; nums.setdefault(sid,[]).append(row.get('number_in_section'))
            for sid,values in nums.items():
                if values!=list(range(1,len(values)+1)): errors.append(f'{g} {u.get("unit_id")} {sid}: non-contiguous number_in_section {values}')

dotted_visible=re.compile(r'^[a-z][a-z0-9_]*(?:\\.[a-z][a-z0-9_]*)+$')
for g in GRADES:
    idx=json.load(open(BASE/g/'index.json',encoding='utf-8'))
    for row in [l for t in idx.get('terms',[]) for u in t.get('units',[]) for l in u.get('lessons',[])]:
        lid=row.get('lesson_id'); d=json.load(open(BASE/g/'lessons'/f'{lid}.json',encoding='utf-8'))
        for path,s in walk_strings(d):
            if any(key in path for key in ('/text','/text_en','/speak_text','/prompt','/title','/label')) and dotted_visible.match(s.strip()):
                err(g,lid,f'student-visible dotted technical path at {path}: {s}')

for g,src in TOOL_MAP.items():
    catalog=json.load(open(ROOT/f'data/games/english/{src}/catalog.json',encoding='utf-8'))
    for lesson in catalog.get('lessons',[]):
        for game in lesson.get('game_definitions') or []:
            items=(game.get('play_data') or {}).get('items')
            if not isinstance(items,list): continue
            seen={}
            for item in items:
                if not isinstance(item,dict) or 'text' not in item or 'category' not in item: continue
                key=re.sub(r'\\s+',' ',str(item.get('text') or '').strip()); cat=str(item.get('category') or '')
                if key in seen and seen[key]!=cat: errors.append(f'{g} {lesson.get("lesson_id")} {game.get("id")}: same visible sorting item maps to different categories: {item.get("text")}')
                seen[key]=cat

m1=json.load(open(ROOT/'data/games/english/middle1/catalog.json',encoding='utf-8'))
pron=next((x for x in m1.get('lessons',[]) if x.get('lesson_id')=='1AM_SEQ2_L03'),None)
if pron:
    g6=next((x for x in pron.get('game_definitions',[]) if x.get('id')=='G06'),None)
    if g6:
        vals=[str(x.get('text') or '').strip() for x in ((g6.get('play_data') or {}).get('items') or []) if isinstance(x,dict)]
        if len(vals)!=len(set(vals)): errors.append('1MS 1AM_SEQ2_L03 G06: duplicate visible sound-matching item remains')

print(json.dumps({'stats':stats,'warnings':warnings,'errors':errors},ensure_ascii=False,indent=2))
sys.exit(1 if errors else 0)
