# Rebuilds ../manager-preview.html from the real page, real DVM programs and simulated radio messages.
# python3 tests/make_preview.py /folder/with/dvmfne-and-dvmhost
import tempfile,json,os,subprocess,sys,time,urllib.request,http.cookiejar,re
M=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0]=[M,M+'/tests']
import test_tracker as T
D=tempfile.mkdtemp(); subprocess.run(['rm','-rf',D])
p=subprocess.Popen([sys.executable,M+'/dvm_manager.py','--conf',D+'/etc','--logs',D+'/log','--run',D+'/run','--bin',sys.argv[1],'--http','--listen','127.0.0.1','--port','18555','--services','process'])
time.sleep(2); op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def api(_path,**d):
    q=urllib.request.Request('http://127.0.0.1:18555/api/'+_path,data=json.dumps(d).encode(),headers={'X-DVM':'1'}); return json.loads(op.open(q).read())
PW='bench password'
api('claim',code=open(D+'/etc/setup-code').read(),password=PW); api('setup',role='both',license=True,name='BENCH',channel=dict(tx=441.0125,nac='293',nomodem=True))
time.sleep(4)
for i,n in enumerate(('Main','Backup')): api('keys/add',kind='TEK',name=n,kid=0x123+i,sln=i+1)
for r,a in ((48207,'APX 8000'),(48210,'APX 8500'),(48211,'APX NEXT')): api('radios/new',rid=r,alias=a,password=PW)
api('radios/save',rid=48215,alias='Spare portable',enabled=True,canRekey=False)
api('tg/save',tgid=2,name='Parrot',alias='Audio test',parrot=True); api('tg/save',tgid=10,name='Encrypted main',alias='AES only',strapping=1,permittedRids=[48207,48210])
g1=api('groups/save',kind='radios',name='Fire'); g2=api('groups/save',kind='radios',name='Trucks',parent=g1['id']); api('groups/assign',kind='radios',items=['48210','48211'],add=[g2['id']]); api('groups/assign',kind='radios',items=['48207'],add=[g1['id']])
t1=api('groups/save',kind='talkgroups',name='Operations'); api('groups/assign',kind='talkgroups',items=['10:1','2:1'],add=[t1['id']])
api('install',want=['bridge','patch']); time.sleep(4)
api('audio/save',kind='bridge',mode='p25',tg=2,source=9001,audio='udp'); api('audio/save',kind='patch',mode='p25',sourceTGID=2,destinationTGID=10,twoWay=True,name='Parrot into main')
api('console/save',srcId=9100,name='Shop desk'); api('console/channel',tg=10,key='123'); api('console/channel',tg=2); api('console/page',name='Station 3',a=853.3,b=1006.9,aSec=1,bSec=3); api('console/page',name='All stations',a=1000,b=0,aSec=2,bSec=0); time.sleep(3)
now=time.time(); f=lambda n:[x for x in os.listdir(D+'/log') if x.startswith(n) and 'act' not in x][0]
host=[];fne=[]
for i,(src,tg,ber) in enumerate([(48207,1,6.8),(48207,1,4.9),(48207,1,3.1),(48207,1,2.2),(48207,1,1.3),(48207,1,.8),(48210,1,.6),(48207,10,.5),(48211,1,1.1),(48210,10,.4),(48207,1,.3),(48207,1,.4)]):
    t=-900+i*60
    host+=[(t,'I','P25 Voice Call, srcId = %d, dstId = %d'%(src,tg),'RF'),(t+6,'I','P25, TDU (Simple Terminator Data Unit), total frames: 33, bits: 40689, undecodable LC: 0, errors: 90, BER: %.4f%%'%ber,'RF')]
    c='peer = 100001, ssrc = 100001, sysId = $001, netId = $BB800, srcId = %d, dstId = %d'%(src,tg)
    fne+=[(t,'I','P25, Call Start, %s, streamId = %d, fromUpstream = 0'%(c,i+5),'MASTER'),(t+6,'I','P25, Call End, %s, duration = 6, streamId = %d, fromUpstream = 0'%(c,i+5),'MASTER')]
fne+=[(a-400,b,c) for a,b,c in T.good(48207)]+[(a-60,b,c) for a,b,c in T.bad(48210)]
fne+=[(-401,'I','P25, PDU (Packet Data Unit), registration ACCEPT, llId = 48207, ipAddr = 192.168.1.10')]
host+=[(-60,'I','P25, PDU (Packet Data Unit), KMM (Key Management Message), blocksToFollow = 2','RF')]
for n,r in (('FNE',fne),('HOST',host)):
    open(D+'/log/'+f(n),'a').write('\n'.join(T.lines(now,sorted(r,key=lambda x:x[0])))+'\n')
time.sleep(3)
o={k:api(k) for k in ('hello','overview','rekeys','radios','keys','channel','network','files','system','link','feeds','control','peers','help','report','unknown','updates','remote','audio','console','groups','commands','sites')}
o['commands']['sent']=[dict(at=time.time()-500,radio=48207,what='check',dir='sent'),dict(at=time.time()-499,radio=48207,what='radio check',dir='answer'),dict(at=time.time()-120,radio=48210,what='rekey',dir='sent')]
o['commands']['pending']={48211:dict(since=time.time()-3000,tries=1,last=time.time()-900,why='Answered Unable to Decrypt on talkgroup 10')}
o['radios']['radios']=[dict(r,pending=o['commands']['pending'].get(r['rid']),last=r['last'] or (time.time()-700 if r['rid']!=48215 else None),peer=100001 if r['rid']!=48215 else None) for r in o['radios']['radios']]
for c in o['console']['channels']: c['running']=True
o['console']['channels'][0]['talking']=dict(src=48207,since=time.time()-3); o['console']['history']=[dict(at=time.time()-900,n=1,src=48210,tg=2,seconds=6.5),dict(at=time.time()-420,n=0,src=48207,tg=10,seconds=12.0),dict(at=time.time()-60,n=0,src=48211,tg=10,emergency=True,kind='alarm'),dict(at=time.time()-40,n=0,src=48211,tg=10,emergency='ack',by='dispatcher')]
o['console']['channels'][0]['alarm']=dict(src=48211,at=time.time()-60,kind='alarm',ack='dispatcher',ackAt=time.time()-40)
N=time.time(); o['hello']['hub']=True; o['system'].update(installed=['fne','host','bridge','patch'],model='Raspberry Pi 4 Model B',pi=True,uart=True,extras=['bridge','patch'])
for i in o['audio']['instances']: i['service']['running']=True
o['center']=dict(on=True,me=dict(api('center')['me'],name='BENCH',model='Raspberry Pi 4 Model B',waiting=2,bad=[],heard=3,calls=12),nodes=[dict(id='a'*12,name='SERVER',online=True,seen=N,info=dict(role='fne',ekc=True,model='Virtual machine',services=dict(fne=True),calls=41,heard=17)),dict(id='b'*12,name='TOWER',online=True,seen=N,info=dict(role='host',model='Raspberry Pi 4 Model B',services=dict(host=True,bridge=True),calls=29,heard=14)),dict(id='c'*12,name='raspberrypi',online=True,seen=N,info=dict(model='Raspberry Pi 4 Model B',services={},installed=[]))])
o['unknown']['rows']=[dict(src='host',at=N-300,tag='RF',text='P25, TSDU (Trunking System Data Unit), unhandled LCO, mfId = $90, lco = $3C',raw=['0000:  3C 90 00 1A 00 BC 4F 00 00 00 7E 21'])]
o['log']=api('log',after=0); o['log']['rows']=[r for r in o['log']['rows'] if r['lvl']!='D'][-260:]
o['settings:host']=api('settings',which='host'); o['settings:fne']=api('settings',which='fne')
for i in o['audio']['instances']: o['settings:%s:%s'%(i['kind'],i['id'])]=api('settings',which='%s:%s'%(i['kind'],i['id']))
for c in o['overview']['chain']:
    if c['id']=='port': c.update(state='ok',detail='Serial port /dev/ttyAMA0 is there and usable.',fix='',go='')
    if c['id']=='modem': c.update(state='ok',detail='Board answers. Firmware protocol 4, tuned to 441.01230 MHz receive, 441.01230 MHz transmit.',fix='')
o['channel'].update(nomodem=False,rxTuning=-200,txTuning=-200,power=10); o['now']=time.time(); o['cal']='I: (MODEM) Modem Ready [Calibration Mode]\nI: (CAL) P25 BER Test\nI: (CAL) P25 TDU, BER: 0.412% (5/1212)\nI: (CAL) P25 TDU, BER: 0.330% (4/1212)\n'
pts=[[x,(.2 if abs(x-400)<520 else round(min(12,.2+(abs(x-400)-520)/40),2))] for x in range(-300,1101,150)]
C=json.load(open(M+'/changes.json')); G=lambda j,**k: dict(dict(at=N-3600,step=None,steps=None,title='',ran=True,running=False,ok=True,failed=False,percent=None),**k)
JL=dict(manager=G('manager'),install=G('install',at=N-90000),check=G('check',at=N-600))
o['updates']=dict(manager=dict(commit='e54e0500',date='2027-01-01',source='/home/pi/dvm-suite/manager',history=C['manager'],check=dict(at=N-600,update=False,changes=[],new=[],programs=[])),
 dvm=dict(update=True,release='2026-11-28',installed=['fne','host'],new=C['programs'][:1],touched=['fne','host'],history=C['programs'],ready=7.4),jobs=JL,
 firmware=dict(release='2026-12-07',state='old',why='',dual=False,port='/dev/ttyAMA0',text='Digital Voice Modem DSP Hotspot [MMDVM_HS_Hat] (ADF7021, DMR, P25, TCXO 14.7456, CW Id) (build 00:44:09 Mar 11 2022)',saved=[dict(file='hat-20261230-101500.bin',text='Digital Voice Modem DSP Hotspot [MMDVM_HS_Hat] (build 00:44:09 Mar 11 2022)')]))
o['remote']=dict(host='radio.example.com',on=True,up=True,saved=True,port=8445,passkeys=[dict(id='a',name='My phone',added=N-864000,used=N-3600),dict(id='b',name='Shop laptop',added=N-400000,used=N-90000)])
o['system'].update(ekc=True,ports=['/dev/ttyAMA0'])
o['strip']=dict(jobs=JL,update=True,waiting=2)
o['system']['waiting']=2; o['sweep']=dict(state='done',points=pts,offset=400,best=400,ber=.21,low=-240,high=1040)
s=json.dumps(o,separators=(',',':'))
s=re.sub(r'("path":"[^"]*(?:assword|resharedKey)"[^}]*?"value":")[^"]*',r'\1sample',s).replace(''+D+'/etc','/etc/dvm').replace(''+D+'/log','/var/log/dvm').replace('</','<\\/')
shim='''<div class="demo">Sample data. Nothing here is connected to a radio, and buttons only pretend.</div><script>{const D=%s,dt=Date.now()/1000-D.now;(function f(o){for(const k in o)typeof o[k]==='object'&&o[k]?f(o[k]):/^(at|started|updated|last|now)$/.test(k)&&typeof o[k]==='number'&&o[k]>1e9&&(o[k]+=dt)})(D);
const rnd=n=>[...crypto.getRandomValues(new Uint8Array(n))].map(b=>b.toString(16).padStart(2,'0')).join('').toUpperCase(),sheets={};let kid=0xF010;
window.DEMO=async(p,d={})=>{if(p==='settings')return structuredClone(D['settings:'+d.which]||D['settings:fne']);if(p==='radios/bulk'||p==='tg/bulk'||p==='keys/bulk')return{done:(d.rids||d.tgs||d.items||[]).length};if(p==='radios/command')return{state:'pending'};if(p==='groups/save')return{id:rnd(3)};if(p==='groups/assign'||p==='groups/delete'||p==='audio/save'||p==='audio/delete'||p==='audio/service'||p==='console/save'||p==='console/channel'||p==='console/channel/delete'||p==='console/page'||p==='console/page/delete'||p==='console/patch'||p==='console/unpatch'||p==='console/clear'||p==='console/monitor')return{};if(p==='console/ack')return{alarm:{src:48211,ack:'dispatcher'}};if(p==='cal/start'){D.sw=0;return{}}if(p==='cal/sweep'){D.sw=D.sw&&!d.stop?0:Date.now();return{}}if(p==='cal/tx'){D.tx=d.on;return{}}if(p==='cal/keep')return{saved:{rxTuning:d.rx,txTuning:d.tx}};if(p==='cal/poll'){const k=D.sw&&Math.floor((Date.now()-D.sw)/700),W=D.sweep;return{running:true,ready:true,tx:!!D.tx,why:'',text:D.cal,auto:!D.sw?null:k<2?{state:'listening',points:[],offset:500}:k<2+W.points.length?{state:'measuring',points:W.points.slice(0,k-1),offset:W.points[k-2][0]}:W}}if(p==='job')return{running:false,ok:true,failed:false,at:Date.now()/1000-3600,step:3,steps:3,title:'Restarting what changed',percent:null,log:['Installing: dvmfne dvmhost','==> [1/3] Getting the ready-made programs','Downloading 7.4 MB','The fingerprint matches.','==> [2/3] Installing','Installed dvmfne','Installed dvmhost','==> [3/3] Restarting what changed','Restarting dvmfne','Restarting dvmhost','Done']};if(p==='control/run')return{result:{units:[{id:48207,site:100001}],total:1}};if(p==='hub/invite')return{command:"curl -fsSk --pinnedpubkey 'sha256//sample' https://suite:8443/get/SUITE1.sample | sudo bash",code:'SUITE1.sample'};if(p==='tokens/add')return{token:'dvm_sample'};if(p==='log')return{rows:d.after?[]:D.log.rows};if(D[p])return structuredClone(D[p]);
const R=D.radios.radios,r=R.find(x=>x.rid==d.rid);
if(p==='radios/new'||p==='radios/newkek'||p==='radios/sheet'){if(p!=='radios/sheet'||!sheets[d.rid])sheets[d.rid]={rid:d.rid,key:rnd(32),kid:kid++,sln:61440,kcv:rnd(3),kmf:9999999};const s=sheets[d.rid];if(!r)R.push({rid:d.rid,alias:d.alias,ip:'',kids:d.kids||[],enabled:true,canRekey:true,ukek:s.kcv,todo:[],ready:true});else Object.assign(r,{ukek:s.kcv,enabled:true,canRekey:true,todo:[],ready:true});return s}
if(p==='radios/delete')D.radios.radios=R.filter(x=>x!==r);if(p==='radios/retire')Object.assign(r,{enabled:false,canRekey:false,ukek:null,ready:false,todo:['Radio is disabled']});
if(p==='board')return{kind:'dvm',proto:4,text:'Digital Voice Modem DSP Hotspot [MMDVM_HS_Hat] (ADF7021, DMR, P25, TCXO 14.7456, CW Id) (build 00:44:09 Mar 11 2022)',dual:false,old:true};if(p==='keys/add'||p==='keys/reveal')return{key:rnd(32),kcv:rnd(3)};if(p==='network/join')return{code:'DVM1.sample-code-only'};if(p==='files/get')return{text:'# The real page shows the file here.\\n',versions:[]};return{file:'',count:0,text:''}}}</script>'''%s
import base64
h=open(M+'/static/index.html').read()
for w in (300,400,500): h=h.replace('/fonts/roboto-%d.woff2'%w,'data:font/woff2;base64,'+base64.b64encode(open(M+'/static/fonts/roboto-%d.woff2'%w,'rb').read()).decode())
h=h.replace('<!--DEMO-->',shim).replace('<title>DVM Manager</title>','<title>DVM Manager</title>\n<meta name="claude:search" content="Clickable prototype of DVM Manager, a web interface for a P25 hotspot and network built on DVMProject. Shows a troubleshooting chain from radio board to rekey, a rekey message ladder, radios with groups and bulk actions, encryption key management, a talkgroup wizard, a dispatch console, bridges and patches, channel tuning, settings and logs. Core blue and warm grey control panel with sample data.">')
open(os.path.join(M,'..','manager-preview.html'),'w').write(h); print(len(h)); p.terminate(); p.wait()
