# fetch.py list|get [DIR]: the racer's photographic source material, about 670 MB:
# models, ground textures and skies from Poly Haven (CC0), checked by md5, and
# the car: "Car Concept", (c) Darmstadt Graphics Group, CC BY 4.0, from the
# Khronos glTF sample assets.
import json,sys,os,urllib.request,hashlib
MODELS=dict(fir_tree_01='1k',tree_small_02='1k',island_tree_02='1k',searsia_lucida='1k',shrub_04='1k',grass_medium_01='1k',boulder_01='1k',namaqualand_boulder_02='1k',rock_face_02='1k',fir_sapling_medium='1k')
TEX=dict(asphalt_02='2k',worn_asphalt='2k',asphalt_pit_lane='2k',rocky_terrain_02='2k',aerial_rocks_02='2k',gravel_floor_02='1k',sparse_grass='2k',aerial_grass_rock='2k')
HDRI=dict(table_mountain_1_puresky='4k',mud_road_puresky='2k')
if len(sys.argv)>2: os.makedirs(sys.argv[2],exist_ok=True); os.chdir(sys.argv[2])
UA={'User-Agent':'asset-fetch/1.0'}
def j(u): return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=UA)))
def get(u,p,md5):
    if os.path.exists(p) and hashlib.md5(open(p,'rb').read()).hexdigest()==md5: return
    os.makedirs(os.path.dirname(p),exist_ok=True)
    d=urllib.request.urlopen(urllib.request.Request(u,headers=UA)).read()
    assert hashlib.md5(d).hexdigest()==md5,u
    open(p,'wb').write(d)
jobs=[]
for n,r in MODELS.items():
    f=j('https://api.polyhaven.com/files/'+n)['blend'][r]['blend']
    jobs.append((f['url'],f'models/{n}/{n}.blend',f['md5'],f['size']))
    for k,v in f['include'].items(): jobs.append((v['url'],f'models/{n}/{k}',v['md5'],v['size']))
for n,r in TEX.items():
    f=j('https://api.polyhaven.com/files/'+n)
    for m,out in (('Diffuse','diff'),('nor_gl','nor'),('Rough','rough'),('AO','ao'),('Displacement','disp')):
        if m in f:
            q=f[m][r]; q=q.get('jpg') or q.get('png'); jobs.append((q['url'],f'tex/{n}_{out}.jpg',q['md5'],q['size']))
for n,r in HDRI.items():
    q=j('https://api.polyhaven.com/files/'+n)['hdri'][r]['hdr']; jobs.append((q['url'],f'hdri/{n}.hdr',q['md5'],q['size']))
by={}
for u,p,m,s in jobs: by['/'.join(p.split('/')[:2])]=by.get('/'.join(p.split('/')[:2]),0)+s
for k,v in by.items(): print('%7.1f MB %s'%(v/1e6,k))
print('total %.0f MB'%(sum(by.values())/1e6))
if sys.argv[1]=='get':
    car='car/CarConcept.glb'
    if not os.path.exists(car):
        os.makedirs('car',exist_ok=True)
        urllib.request.urlretrieve('https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/CarConcept/glTF-Binary/CarConcept.glb',car)
    from concurrent.futures import ThreadPoolExecutor
    list(ThreadPoolExecutor(6).map(lambda t:get(*t[:3]),jobs)); print('done')
