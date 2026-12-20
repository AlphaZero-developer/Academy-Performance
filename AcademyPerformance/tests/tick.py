import pickle,io,zlib,collections,struct,re
class Safe(pickle.Unpickler):
 def find_class(self,*a): raise ValueError()
f=open("game/archive.rpa","rb")
f.seek(int(f.readline().split()[1],16))
d=Safe(io.BytesIO(zlib.decompress(f.read()))).load()
def read(n):
 a,b,c=d[n][0];f.seek(a^0x42424242);return c+f.read((b^0x42424242)-len(c))
import textwrap,subprocess
def part(n,*ranges):
 lines=read('system/'+n+'.rpy').decode('utf8').splitlines()
 return '\n'.join(textwrap.dedent('\n'.join(lines[a-1:b])) for a,b in ranges)+'\n'
src=part('module_moving_to_location',(15,17),(33,35),(136,341),(352,544))+part('activity_RNPCs_new',(18,64),(68,79),(102,108),(173,178),(302,455))+part('NPC_system',(100,120))

del d
f.close()
import sys,os,copy,json,hashlib
N=int(sys.argv[1])
import sys,ctypes as ct,random,time,gc,math,collections
from types import SimpleNamespace as NS
from collections.abc import Mapping,Sequence
sys.path.insert(0,'game/python-packages')
import academy_time_runtime,academy_distribution_runtime as rt,academy_npc_routines as ar,rnpc_refusal_logic
academy_distribution_runtime=rt
class D(dict): pass
store=sys.modules['__main__']
renpy=NS(random=random.Random(42))
rt._store=store
rt._api=NS(game=NS(after_rollback=False))
persistent=NS(no_activity=False,maximum_RNPCs_in_location=20,interval_calculations=0,generate_chubby=True,milfs_in_the_game=True)
quest_giver_list=list_for_doesnt_show_RNPCs=()
what_are_doing=D()
location_gg='school_class1'
is_rain=False
location_dict={}
number_npc_max=N
procent_npc_generate=100
def normalize_npc_record(x):return x
def all_npc_list(is_eval=True):return {j:globals()['npc'+str(j)] for j in range(1,N+1)}
def clockset(t):
 global hour,minute,days,weeks,month,years
 c=ar.calendar(t)
 hour,minute,days,weeks,month,years=[c[x] for x in ('hour','minute','day','week','month','year')]
def ram():
 m=(ct.c_size_t*12)()
 ct.windll.psapi.GetProcessMemoryInfo(ct.c_void_p(-1),ct.byref(m),ct.sizeof(m)) or sys.exit('ram error')
 return [round(m[i]/1048576,2) for i in (2,1)]

academy_npc_routines=ar
def _npc_needs_restore(x):return False
exec(src)
folder=os.path.abspath('game/academy_performance')
sys.path.insert(0,folder)
import ap_npc as ap
base=_rnpc_routine_tick_changed_steps
threads=int(sys.argv[2])
if threads:
 assert ap.install(store, folder, threads, log=lambda x: print(x,file=sys.stderr))
native=_rnpc_routine_tick_changed_steps

def reset():
 global is_rain,what_are_doing,location_dict,RNPC_for_cohabitation
 rt.reset()
 renpy.random.seed(42)
 location_dict={}
 what_are_doing=D()
 is_rain=False
 RNPC_for_cohabitation={}
 for j in range(1,N+1):
  globals()['npc'+str(j)]=D(id_npc=j,activity=0,location_npc='apartament',school_class_npc=j%3+1,gender_npc=1+j%2,school_absenteeism=j*17%41,night_walk=j*13%51,bravery=j%100,appearance=D(depravity=j*7%101),is_this_teacher=j%20==0,romantic_partner=0,npc_activity=0)
def state():
 return (rt._actors,rt._due,rt._decisions,rt._actor_locations,location_dict,getattr(store,'npc_in_location',[]),renpy.random.getstate())
def tick(t):
 clockset(t)
 return rnpc_routine_tick()
def diff(a,b,path=''):
 if a==b:return
 if isinstance(a,dict) and isinstance(b,dict):
  for k in a.keys()|b.keys():diff(a.get(k,'<missing>'),b.get(k,'<missing>'),path+'/'+str(k))
 elif isinstance(a,(list,tuple)) and isinstance(b,(list,tuple)):
  for k,(u,v) in enumerate(zip(a,b)):diff(u,v,path+'/'+str(k))
 raise AssertionError((path,repr(a)[:350],repr(b)[:350]))
def events():
 global is_rain,RNPC_for_cohabitation
 reset()
 for i in range(1,N+1):
  npc=globals()['npc'+str(i)]
  npc.update(night_walk=i*19%101,school_absenteeism=i*13%101)
  if i%7==0:npc['character_trait']='Агрессивный'
  if i%11==0:npc['is_this_milf']=True;npc['work_of_RNPCs']='medical'
  if i%17==0:npc['work_of_RNPCs']=D(start_work=22,end_work=5,location_for_work=('gym',))
  if i%23==0:npc['event_locked']=True
  if i%8 in (2,3):npc['romantic_partner']='npc'+str(i^1)
  if i%13==0:npc['permanently_in_home']=True
  if i%5==1:npc['club_npc_name']='Клуб плавания'
  if i%19==0:what_are_doing['npc'+str(i)]=D(date=(0,1,1,2),location={10:'park'},activity={10:21})
 RNPC_for_cohabitation={'id':1,'state':True}
 for t in [0,1,2,15,59,60,61,360,479,480,500,531,599,600,655,721,780,795,810,840,965,1050,1100,1320,1439,1440,1570,2970,12120,12200,13000,13001,25000,35222,2400,2460]:
  if t in (480,780,1050,1439):is_rain=not is_rain
  if t==599:npc1['common_cold']=True;rt.invalidate('npc1')
  if t==600:npc2['_routine_state']['awake_until']=700;rt.invalidate('npc2')
  if t==1440:rt.reset()
  if t==2460:persistent.interval_calculations=1
  yield t,tick(t),copy.deepcopy(state())
 persistent.interval_calculations=0

if sys.argv[3]=='test':
 _rnpc_routine_tick_changed_steps=base
 refs=list(events())
 _rnpc_routine_tick_changed_steps=native
 for expected,actual in zip(refs,events(),strict=True):
  diff(expected,actual,str(actual[0]))
 print('OK',len(refs),ap.stats)
 assert ap.stats['advance']>N and not ap.stats['errors'] and not ap.stats['fallback']

elif sys.argv[3]=='bench':
 for delta in (60,1440,10080):
  reset()
  now=8*1440+600
  _rnpc_routine_tick_changed_steps=base
  tick(now-delta)
  _rnpc_routine_tick_changed_steps=native
  clockset(now)
  gc.collect()
  mem=ram()
  stats=ap.stats.copy()
  t=time.perf_counter()
  cpu=time.process_time()
  rnpc_routine_tick()
  elapsed=time.perf_counter()-t
  cpu=time.process_time()-cpu
  rss,peak=ram()
  used=ap.stats-stats
  assert not threads or used['decision']==N and used['next_update']==N,used
  assert all(n['_routine_state']['updated_at']==now for n in rt._actors.values())
  digest=hashlib.sha256(json.dumps(state(),sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
  print(N,threads,delta,round(elapsed*1000,3),round(cpu*1000,3),mem[0],rss,peak,digest,used['decision'],flush=True)
elif sys.argv[3]=='types':
 def exact(a,b,path):
  if isinstance(a,dict) and isinstance(b,dict):
   if list(a)!=list(b):print('order',path,list(a)[:10],list(b)[:10]);return
   for k in a:exact(a[k],b[k],path+'/'+str(k))
  elif isinstance(a,(list,tuple)) and isinstance(b,(list,tuple)):
   for j,(u,v) in enumerate(zip(a,b)):exact(u,v,path+'/'+str(j))
  elif type(a)!=type(b) or a!=b:print(path,repr(a),repr(b))
 for delta in (60,1440,10080):
  for mode in (base,native):
   reset()
   _rnpc_routine_tick_changed_steps=base
   tick(8*1440+600-delta)
   _rnpc_routine_tick_changed_steps=mode
   tick(8*1440+600)
   if mode==base: ref=copy.deepcopy(state())
   else:
    diff(ref,state(),str(delta))
    exact(ref,state(),str(delta))

