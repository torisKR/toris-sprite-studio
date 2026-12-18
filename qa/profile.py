"""Repro in the same headless Chromium instance; no external files or services."""
import argparse,json,statistics,tempfile,time,random,sys
from pathlib import Path
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
P=Path(__file__).resolve().parents[1]
q=argparse.ArgumentParser();q.add_argument('--binary',default='/tmp/chromium');q.add_argument('--screens',type=Path);q.add_argument('--sheets',type=int,default=96);q.add_argument('--repeats',type=int,default=3);q.add_argument('--retry',type=int,default=2);args=q.parse_args()
def fixture(project,n):
 keys=('idle','walk','dash','guard','strike','jump')
 for k in range(n):
  path=project/('chapter%02d'%(k//12+1))/('scout%03d'%(k+1));path.mkdir(parents=True)
  image=Image.new('RGBA',(1024,768));d=ImageDraw.Draw(image);rng=random.Random(k)
  rows={}
  for r,key in enumerate(keys):
   rows[key]=[]
   for f in range(8):
    x=f*128;y=r*128;b=f%3
    dark=(33,36,45,255);accent=(80+k*5%145,110+k*7%125,75+k*13%160,255)
    d.ellipse((x+32,y+108,x+95,y+115),fill=(18,27,33,96))
    d.polygon([(x+28,y+82+b),(x+47,y+17+b),(x+80,y+14+b),(x+105,y+70+b),(x+91,y+106),(x+39,y+109)],outline=dark,fill=accent,width=3)
    d.rounded_rectangle((x+38,y+35+b,x+88,y+68+b),radius=8,fill=(228,171,127),outline=dark,width=3)
    d.line((x+61,y+43+b,x+65,y+55+b),fill=dark,width=4);d.line((x+75,y+47+b,x+80,y+48+b),fill=dark,width=3)
    d.rectangle((x+42,y+89,x+90,y+99),outline=dark,fill=(203,145,94),width=3)
    for m in range(28):
     a=rng.randrange(40,86);z=rng.randrange(72,105)
     d.point((x+a,y+z),fill=(max(accent[0]-55,0),max(accent[1]-40,0),max(accent[2]-30,0),255))
    rows[key].append(dict(x=x,y=y,w=128,h=128))
  image.save(path/'asset.png',compress_level=3)
  j=dict(game_input='asset.png',frame_layout=dict(sheetWidth=1024,sheetHeight=768,rows=rows),animation=dict(rows={x:{'frames':8,'fps':12,'loop':True} for x in rows}))
  (path/'manifest.json').write_text(json.dumps(j))
# Same instrumentation in both pages. The mark samples presentation scheduling, not device FPS.
probe="""() => {
 const m=window.__profile={obj:0,bitmap:0,canvasSize:0,draws:0,rafDelta:[],long:[]};
 const bit=window.createImageBitmap.bind(window);window.createImageBitmap=(...args)=>{m.bitmap++;return bit(...args)};
 const mk=URL.createObjectURL.bind(URL);URL.createObjectURL=b=>{m.obj++;return mk(b)};
 for(const key of ['width','height']){const desc=Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype,key);Object.defineProperty(HTMLCanvasElement.prototype,key,{...desc,set(n){m.canvasSize++;desc.set.call(this,n)}});}
 const draw=CanvasRenderingContext2D.prototype.drawImage;CanvasRenderingContext2D.prototype.drawImage=function(...args){m.draws++;return draw.apply(this,args);};
 try{new PerformanceObserver(l=>m.long.push(...l.getEntries().map(e=>e.duration))).observe({type:'longtask',buffered:true});}catch{}
 let last=0;function tick(now){if(last)m.rafDelta.push(now-last);last=now;requestAnimationFrame(tick);}requestAnimationFrame(tick);
}"""
def reset(page):page.evaluate("() => {for(const k in __profile)__profile[k]=Array.isArray(__profile[k])?[]:0}")
def summary(page):
 j=page.evaluate("() => structuredClone(__profile)")
 samples=sorted(j.pop('rafDelta'));task=j.pop('long')
 j.update(raf_n=len(samples),p95_raf_ms=round(samples[round((len(samples)-1)*.95)],1) if samples else 0,worst_raf_ms=round(samples[-1],1) if samples else 0,longtasks=len(task),worst_long_ms=max(task,default=0))
 return j
def check(browser,src,project,label,last):
 page=browser.new_page(viewport={'width':1440,'height':900});page.add_init_script("("+probe+")()");errors=[];requests=[]
 page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda x:requests.append(x.url))
 page.goto(src.as_uri());page.wait_for_selector('#cv-b');page.get_by_role('button',name='Browse folder').click()
 reset(page);t=time.monotonic();page.locator('#gallery-folder').set_input_files(str(project));expect(page.locator('#catalog-summary')).to_contain_text(str(args.sheets*6)+' ready clips',timeout=30000)
 expect(page.locator('#catalog-summary')).to_contain_text('shown by filters',timeout=30000)
 complete=(time.monotonic()-t)*1000
 page.wait_for_timeout(700);scan=summary(page)
 scan['completed_ms']=round(complete)
 scan['cards']=page.locator('.catalog-card').count()
 reset(page);t=time.monotonic()
 for key in ['scout024',f'scout{args.sheets//2:03d}','idle',f'scout{args.sheets:03d}',f'chapter{((args.sheets-1)//12)+1:02d}']:
  page.locator('#catalog-search').fill(key);page.wait_for_timeout(70)
 page.wait_for_timeout(650);filter=summary(page)
 filter['script_ms']=round((time.monotonic()-t)*1000)
 if args.screens and last and label=='candidate':
  page.locator('#catalog-search').fill('scout024');page.wait_for_timeout(700)
  page.screenshot(path=args.screens/'sprite-gallery-upgrade-desktop.png')
 page.get_by_role('button',name='Close gallery').click()
 # Paint many loops, after settle; capture actual stage-canvas backing-size writes and RAF cadence.
 page.locator('#fps').fill('60');reset(page);page.locator('#play').click()
 page.wait_for_timeout(1800);page.locator('#play').click();play=summary(page)
 assert not errors,errors;assert not any(x.startswith(('http:','https:','ws:','wss:')) for x in requests)
 page.close()
 return {'scan':scan,'filter':filter,'play':play}
with sync_playwright() as p,tempfile.TemporaryDirectory() as d:
 project=Path(d)/'procedural-scouts';fixture(project,args.sheets)
 if args.screens:args.screens.mkdir(parents=True,exist_ok=True)
 runs={'baseline':[],'candidate':[]};failed=[]
 for i in range(args.repeats):
  for k in (('baseline','candidate') if i%2==0 else ('candidate','baseline')):
   src=P/'web'/('baseline.html' if k=='baseline' else 'index.html')
   for attempt in range(args.retry):
    b=p.chromium.launch(executable_path=args.binary,args=["--disable-gpu","--renderer-process-limit=2"],ignore_default_args=["--disable-dev-shm-usage"])
    try:
     result=check(b,src,project,k,i==args.repeats-1);version=b.version
     runs[k].append(result);print(k,result,file=sys.stderr,flush=True);break
    except Exception as e:
     failed.append({'version':k,'round':i,'reason':str(e)[-240:]});print('trial failed',k,attempt,str(e)[-200:],file=sys.stderr,flush=True)
     if attempt==args.retry-1:raise
    finally:b.close()
 print(json.dumps({'dataset':{'sheets':args.sheets,'clips':args.sheets*6,'width':1024,'height':768,'folder_bytes':sum(x.stat().st_size for x in project.rglob('*') if x.is_file())},'browser':version,'failed_trials':failed,'runs':runs,'medians':{k:{scenario:{metric:round(statistics.median(r[scenario][metric] for r in one),1) for metric in one[0][scenario]} for scenario in one[0]} for k,one in runs.items()}},indent=2))
