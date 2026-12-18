"""Optional browser integration tests: pip install playwright; playwright install chromium.
Run: python tests/ui_smoke.py [--screens DIR] [--binary /path/to/chromium]
No installation or external engine is required to use the application itself.
"""
import argparse,json,struct,tempfile,zlib
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
def run():
 p=argparse.ArgumentParser();p.add_argument('--binary');p.add_argument('--screens',type=Path);p.add_argument('--without-worker',action='store_true');args=p.parse_args()
 if args.screens:args.screens.mkdir(parents=True,exist_ok=True)
 source=ROOT/'examples'/'lantern-fox';png=source/'lantern-fox-b.png';manifest=json.loads(png.with_suffix('.json').read_text())
 with sync_playwright() as runner,tempfile.TemporaryDirectory() as tmp:
  browser=runner.chromium.launch(executable_path=args.binary,args=["--disable-gpu","--renderer-process-limit=2"],ignore_default_args=["--disable-dev-shm-usage"]);page=browser.new_page(viewport={'width':1320,'height':850},device_scale_factor=1)
  if args.without_worker:page.add_init_script('window.Worker = class { constructor() { throw new Error("Test: worker unavailable"); } };')
  errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda req:requests.append(req.url))
  page.goto((ROOT/'web'/'index.html').as_uri());page.wait_for_selector('#cv-b');assert page.locator('#coverage').inner_text()=='67%'
  assert page.locator('#counter').inner_text()=='1 / 12' and page.locator('#loop-sec').inner_text()=='1.00 s'
  if args.screens:page.screenshot(path=args.screens/'sprite-studio-desktop.png',full_page=True)
  for w in [320,390,744,800,1024,1440]:
   page.set_viewport_size({'width':w,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   if args.screens and w==390:page.screenshot(path=args.screens/'sprite-studio-mobile.png',full_page=True)
  page.get_by_role('button',name='Revision frame 7',exact=True).click();assert page.locator('#no-a').is_visible() and page.locator('#cv-b').is_visible()
  page.get_by_role('button',name='Revision frame 9, missing source',exact=True).click();assert page.locator('#no-a').is_visible() and page.locator('#no-b').is_visible()
  page.locator('#target').fill('4');assert page.locator('#balance').inner_text()=='4 source frames extend beyond target.'
  page.locator('#fps').fill('24');assert page.locator('#b-sec').inner_text()=='0.33 s';page.locator('#fps').fill('0');assert 'Last valid' in page.locator('#budget-error').inner_text()
  page.locator('#fps').fill('30');page.locator('#target').fill('4096')
  page.locator('#scrub').fill('4096');assert page.locator('#counter').inner_text()=='4096 / 4096';assert page.locator('.thumb').count()<=24
  page.get_by_role('button',name='Load demo').click();expect(page.locator("#counter")).to_have_text("1 / 12")
  page.locator('#clip-b').select_option('idle');assert page.locator('#fps').input_value()=='6' and '4 frames' in page.locator('#meta-b').inner_text()
  page.get_by_role('button',name='Import or configure revision sheet').click();page.locator('#png').set_input_files(str(png));assert page.locator('#mode').input_value()=='grid'
  page.locator('#cols').fill('7');page.locator('#apply').click();expect(page.locator('#import-err')).to_contain_text('evenly')
  page.locator('#cols').fill('8');page.locator('#rows').fill('2');page.locator('#used').fill('17');page.locator('#apply').click();expect(page.locator('#import-err')).to_contain_text('capacity')
  page.locator('#used').fill('9');page.locator('#apply').click();page.wait_for_selector('#importer',state='hidden');assert '9 frames' in page.locator('#meta-b').inner_text()
  def pick(j,name='lantern-fox-b.png'):
   page.locator('#png').set_input_files({'name':name,'mimeType':'image/png','buffer':png.read_bytes()})
   page.locator('#mode').select_option('manifest');page.locator('#json').set_input_files({'name':'test.json','mimeType':'application/json','buffer':json.dumps(j).encode()})
  page.get_by_role('button',name='Import or configure revision sheet').click();pick({});page.locator('#apply').click();expect(page.locator('#import-err')).to_contain_text('Unsupported JSON')
  bad=json.loads(json.dumps(manifest));bad['frame_layout']['rows']['idle'][0]['x']=png.stat().st_size;pick(bad);page.locator('#apply').click();expect(page.locator('#import-err')).to_contain_text('outside')
  pick(manifest,'renamed.png');page.locator('#apply').click();expect(page.locator('#mismatch-box')).to_be_visible();page.locator('#mismatch').check()
  page.locator('#apply').click();page.wait_for_selector('#importer',state='hidden');assert page.locator('#clip-b').input_value()=='idle'
  page.locator('#clip-b').select_option('walk');assert page.locator('#fps').input_value()=='12'
  page.get_by_role('button',name='Import or configure revision sheet').click()
  def bad_png(data,message):
   page.locator('#png').set_input_files({'name':'bad.png','mimeType':'image/png','buffer':data})
   page.locator('#apply').click();expect(page.locator('#import-err')).to_contain_text(message)
  def chunk(tag,data):
   return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
  static=png.read_bytes()
  bad_png(b'not an image','not a PNG')
  # Valid PNG framing + APNG animation marker before its first image-data chunk.
  bad_png(static[:33]+chunk(b'acTL',struct.pack('>II',2,0))+static[33:],'Animated PNG')
  for tag in (b'fcTL',b'fdAT'):bad_png(static[:33]+chunk(tag,b'')+static[33:],'Animated PNG')
  bad_png(static[:-1],'missing or truncated end');bad_png(static+b'extra','invalid end')
  broken=bytearray(static);broken[32]^=1
  bad_png(bytes(broken),'checksum mismatch')
  page.keyboard.press('Escape')
  page.get_by_role('button',name='Grid on').click();assert page.locator('#grid-toggle').get_attribute('aria-pressed')=='false'
  page.locator('h1').click();page.keyboard.press('ArrowRight');assert page.locator('#counter').inner_text()=='2 / 12'
  page.keyboard.press('Space');expect(page.locator("#counter")).not_to_have_text("2 / 12");page.keyboard.press('Space');assert page.locator('#play').get_attribute('aria-pressed')=='false'
  with page.expect_download() as dl:page.locator('#export').click()
  path=Path(tmp)/'plan.json';dl.value.save_as(path);j=json.loads(path.read_text());assert j['assets'][1]['frames']==8 and j['assets'][1]['missing']==4 and j['fps']==12 and 'base64' not in path.read_text()
  assert page.locator('#shelf-asset option').count()==4
  page.locator('#shelf-asset').select_option('3');page.locator('#load-a').click();assert '9 frames' in page.locator('#meta-a').inner_text()
  page.locator('#forget').click();assert page.locator('#shelf-asset option').count()==3 and '9 frames' in page.locator('#meta-a').inner_text()
  page.reload();page.wait_for_selector('#cv-a');assert page.locator('#shelf-asset option').count()==2
  # Gallery folder import: repeat basenames in nested runs and keep broken entries visible.
  project=Path(tmp)/'pixel-project';fixtures=source
  for name in ('first/run','second/run','missing/run','invalid/run','animated/run','outside/run'):
   (project/name).mkdir(parents=True)
  def jfile(path,value):path.write_text(json.dumps(value))
  def make_run(which,opt,raw):
   d=project/which/'run';(d/'ink.png').write_bytes(raw)
   doc=json.loads((fixtures/f'lantern-fox-{opt}.json').read_text());doc['game_input']='./ink.png'
   jfile(d/'manifest.json',doc);return doc
  first=make_run('first','a',(fixtures/'lantern-fox-a.png').read_bytes())
  second=make_run('second','b',static)
  many={**second,"frame_layout":{**second["frame_layout"],"rows":{f"pose-{n:02}":[second['frame_layout']['rows']['walk'][0]] for n in range(26)}},"animation":{}}
  jfile(project/'second'/'run'/'many-manifest.json',many)
  jfile(project/'missing'/'run'/'manifest.json',second)
  jfile(project/'invalid'/'run'/'manifest.json',{"foo":8})
  make_run('animated','b',static[:33]+chunk(b'acTL',struct.pack('>II',2,0))+static[33:])
  jfile(project/'outside'/'run'/'manifest.json',{**first,"game_input":"../ink.png"})
  (project/'stray.png').write_bytes(static)
  (project/'moving.gif').write_bytes(b'GIF89a')
  jfile(project/'package.json',{"name":"test"})
  page.get_by_role('button',name='Browse folder').click()
  page.locator('#gallery-folder').set_input_files(str(project))
  expect(page.locator('#catalog-summary')).to_contain_text('30 ready clips · 1 missing PNG · 3 invalid · 1 unpaired PNG · 1 GIF/WebP')
  expect(page.locator('#catalog-summary')).to_contain_text('1 other JSON skipped')
  expect(page.locator('#catalog-page')).to_have_text('Page 1 / 2')
  page.locator('#catalog-next').click();expect(page.locator('#catalog-page')).to_have_text('Page 2 / 2')
  page.locator('#catalog-search').fill('first/run');expect(page.locator('.catalog-card')).to_have_count(2)
  expect(page.locator('.catalog-preview canvas').first).to_be_attached()
  page.get_by_role('button',name='Select walk · pixel-project/first/run/ink.png').click();expect(page.locator('#catalog-details h3')).to_have_text('walk');page.get_by_role('button',name='Assign selected clip to A').click();page.wait_for_selector('#gallery',state='hidden');assert '6 frames' in page.locator('#meta-a').inner_text()
  page.get_by_role('button',name='Browse folder').click()
  page.locator('#catalog-search').fill('second/run');page.locator('#catalog-filter').select_option('ready')
  clip=page.get_by_role('button',name='Select walk · pixel-project/second/run/ink.png');clip.focus();page.keyboard.press('Enter');expect(clip).to_have_attribute('aria-pressed','true');page.keyboard.press('Shift+Enter');expect(page.get_by_role('button',name='Assign selected clip to A')).to_be_focused();page.get_by_role('button',name='Assign selected clip to B').click();page.wait_for_selector('#gallery',state='hidden');assert '8 frames' in page.locator('#meta-b').inner_text()
  expect(page.locator('.sheet').nth(0)).to_contain_text('pixel-project/first/run/ink.png');expect(page.locator('.sheet').nth(1)).to_contain_text('pixel-project/second/run/ink.png')
  with page.expect_download() as dl:page.locator('#export').click()
  dl.value.save_as(path);j=json.loads(path.read_text());assert j['assets'][1]['sheet_path']=='pixel-project/second/run/ink.png'
  # Repainting the same selected asset during a debounced query is not a new selection.
  page.get_by_role('button',name='Browse folder').click()
  page.locator('#catalog-search').fill('first/run')
  first_walk=page.get_by_role('button',name='Select walk · pixel-project/first/run/ink.png')
  first_walk.click();expect(page.locator('.catalog-inspector .catalog-focus-hero canvas')).to_have_count(1)
  page.evaluate("""() => {
    window.releasePending=null;window.heldRead=readPng;
    readPng=f=>new Promise(resolve=>{window.releasePending=()=>heldRead(f).then(resolve);});
    const q=document.getElementById("catalog-search");q.value="walk";q.dispatchEvent(new Event("input"));
    document.querySelector("#catalog-details .catalog-assign button:nth-child(2)").click();
  }""")
  expect(page.get_by_role('button',name='Select idle · pixel-project/first/run/ink.png')).to_have_count(0)
  expect(first_walk).to_have_attribute('aria-pressed','true')
  expect(page.locator('#catalog-details .catalog-focus-hero canvas')).to_have_count(1)
  expect(page.get_by_role('button',name='Assign selected clip to B')).to_be_disabled()
  page.evaluate("async () => {await releasePending();readPng=heldRead}")
  page.wait_for_selector('#gallery',state='hidden')
  expect(page.locator('#meta-b')).to_contain_text('6 frames')
  expect(page.locator('.sheet').nth(1)).to_contain_text('pixel-project/first/run/ink.png')
  page.get_by_role('button',name='Browse folder').click()
  page.get_by_role('button',name='Select walk · pixel-project/second/run/ink.png').click()
  page.get_by_role('button',name='Assign selected clip to B').click()
  page.wait_for_selector('#gallery',state='hidden')
  expect(page.locator('#meta-b')).to_contain_text('8 frames')
  # A slow A/B assignment must not overwrite a newly reopened modal.
  page.get_by_role('button',name='Browse folder').click()
  page.evaluate("() => {window.releasePending=null;window.heldRead=readPng;readPng=f=>new Promise(resolve=>{window.releasePending=()=>heldRead(f).then(resolve);})}")
  page.get_by_role('button',name='Assign selected clip to A').click()
  expect(page.locator('#gallery')).to_be_visible()
  page.get_by_role('button',name='Close gallery').click()
  page.get_by_role('button',name='Browse folder').click()
  expect(page.get_by_role('button',name='Assign selected clip to A')).to_be_disabled()
  expect(page.locator('#catalog-details [data-assignment-state]')).to_contain_text('Finishing an image load')
  page.evaluate("async () => {await releasePending();readPng=heldRead}")
  expect(page.get_by_role('button',name='Assign selected clip to A')).to_be_enabled()
  expect(page.locator('#gallery')).to_be_visible();expect(page.locator('.sheet').nth(0)).to_contain_text('pixel-project/first/run/ink.png')
  page.locator('#catalog-search').fill('');page.locator('#catalog-filter').select_option('invalid')
  assert page.locator('.catalog-card').count()==3;expect(page.locator('#catalog-items')).to_contain_text('Animated PNG');expect(page.locator('#catalog-items')).to_contain_text('no absolute or parent paths')
  page.locator('#catalog-filter').select_option('missing');assert page.locator('.catalog-card').count()==1
  page.locator('#catalog-filter').select_option('unsupported');expect(page.locator('#catalog-items')).to_contain_text('moving.gif')
  page.locator('#catalog-filter').select_option('loose')
  page.get_by_role('button',name='Select stray.png').click();page.get_by_role('button',name='Assign selected clip to B').click();page.wait_for_selector('#importer');assert page.locator('#mode').input_value()=='grid';page.get_by_role('button',name='Cancel').click();expect(page.locator('#meta-b')).to_contain_text('8 frames')
  if args.screens:
   page.get_by_role('button',name='Browse folder').click();page.locator('#catalog-filter').select_option('ready');page.locator('#catalog-search').fill('first/run')
   expect(page.locator('.catalog-preview canvas')).to_have_count(2);page.screenshot(path=args.screens/'sprite-studio-gallery.png')
   page.set_viewport_size({'width':390,'height':844});expect(page.locator('#catalog-details')).to_be_visible();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   page.get_by_role('button',name='Select walk · pixel-project/first/run/ink.png').click();expect(page.locator('#catalog-details')).to_contain_text('Assigned to A')
   page.screenshot(path=args.screens/'sprite-gallery-upgrade-mobile.png')
   page.set_viewport_size({'width':1320,'height':900})
   page.get_by_role('button',name='Close gallery').click()
  page.reload();page.get_by_role('button',name='Browse folder').click();expect(page.locator('#catalog-summary')).to_have_text('Choose a folder to begin.')
  page.evaluate('scanFolder({length:20001})');expect(page.locator('#catalog-summary')).to_contain_text('exceeds 20,000 files')
  page.get_by_role('button',name='Close gallery').click()
  page.get_by_role('button',name='Import or configure revision sheet').click();page.locator('#mode').select_option('grid')
  page.locator('#cols').fill('16');page.locator('#rows').fill('16');page.locator('#used').fill('200');page.locator('#apply').click()
  page.wait_for_selector('#importer',state='hidden');page.locator('#target').fill('201')
  expect(page.locator('#coverage')).to_have_text('99%');expect(page.locator('#balance')).to_contain_text('1 more frame')
  assert not errors,errors;assert not any(uri.startswith(('http:','https:','ws:','wss:')) for uri in requests),requests
  browser.close()
 print('PASS: original artwork, six responsive widths, A/B missing slots, target/surplus, timing validation, 4,096-slot scrub, manifest state + fps, grid validation, filename confirmation, invalid PNG/APNG, keyboard playback, session shelf, recursive gallery with same basenames, lazy previews, search, errors, local export, no network.')
if __name__=='__main__':run()
