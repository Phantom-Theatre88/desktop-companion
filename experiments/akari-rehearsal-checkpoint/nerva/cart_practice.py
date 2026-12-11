"""Learn gaze coordination independently for watching and avoiding."""
import math,statistics
OPTIONS=(
 (16.,11.,13.,.50),(19.,13.,16.,.57),(21.,14.,18.,.60),(18.,12.,15.,.63),
)
class CartPractice:
 def __init__(self,db,mode):
    self.db,self.mode=db,mode
    if mode=='train':
        with db:db.execute("""CREATE TABLE IF NOT EXISTS cart_practice_v1(
        trial TEXT PRIMARY KEY, skill TEXT, scene TEXT, recipe INTEGER, error REAL, swing REAL, safe INTEGER)""")

 def rows(self,skill):
    if self.mode=='off' or not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='cart_practice_v1'").fetchone():return []
    return self.db.execute('SELECT scene,recipe,error,swing,safe FROM cart_practice_v1 WHERE skill=?',(skill,)).fetchall()

 def winner(self,skill):
    rows=self.rows(skill); eligible=[]
    for i in range(1,len(OPTIONS)):
        subset=[r for r in rows if r[1]==i]
        if any(not r[-1] for r in subset):continue
        ratios=[]
        for scene in {r[0] for r in subset}:
            base=[r for r in rows if r[0]==scene and r[1]==0 and r[-1]]
            new=[r for r in subset if r[0]==scene]
            if not base:continue
            mean=lambda a,k:statistics.mean(r[k] for r in a)
            ratios.append((mean(new,2)/max(.015,mean(base,2)),mean(new,3)/max(.08,mean(base,3))))
        if len(ratios)>=2 and all(e<.985 and s<1.28 for e,s in ratios):
            eligible.append((statistics.mean(e for e,_ in ratios),i))
    return min(eligible,default=(1.,0))[1]

 def propose(self,seen,reply):
    skill=reply['intent']
    if skill not in ('cart_watch','cart_avoid') or self.mode=='off':return None
    box=next((o for o in seen['visible'] if o.get('id')==reply.get('object') and o.get('kind')=='moving_box'),None)
    if not box:return None
    scene=f"{seen['place']}:{round(float(box.get('observed_lateral_speed_m_s',.87))*10)}"
    rows=self.rows(skill); i=self.winner(skill) if self.mode!='baseline' else 0
    if self.mode=='train':
        here=[r for r in rows if r[0]==scene]
        tried={r[1] for r in here}; blocked={r[1] for r in rows if not r[-1]}
        i=next((j for j in range(len(OPTIONS)) if j not in tried and (j==0 or j not in blocked)),i)
        if len(here)>=len(OPTIONS) and len(here)%7==0:i=0
    return {'skill':skill,'recipe':i,'scene':scene,'settings':{'gaze':OPTIONS[i]},'mode':self.mode}

 def accept(self,plan,body,uid):
    base={**plan,'state':'no-readback','safe':False}
    if body.get('id')!=uid or body.get('practice_readback',{}).get('recipe')!=plan['recipe']:return base
    if body.get('world_status') in ('cart_reflex','body_unavailable'):
        return {**base,'state':'excluded-environment'}
    g=body.get('cart_gaze',{})
    all_samples=g.get('samples',[])
    if not all_samples or max(s['box_x'] for s in all_samples)-min(s['box_x'] for s in all_samples)<.80:return base
    # Score tracking only while the observed target moves. The collision
    # guard may pause the box; it is neither a success metric nor learnable.
    samples=[y for x,y in zip(all_samples,all_samples[1:]) if y['t']>.38 and abs(y['box_x']-x['box_x'])>.009]
    if len(samples)<7:return base
    v=[abs(y['head_yaw']-x['head_yaw'])/(y['t']-x['t']) for x,y in zip(samples,samples[1:]) if y['t']-x['t']>.01]
    if len(v)<2:return base
    e=statistics.mean(abs(s['target_yaw']-s['head_yaw']) for s in samples)
    swing=statistics.quantiles(v,n=10,method='inclusive')[-1]
    if not all(math.isfinite(x) for x in (e,swing)):return base
    avoid=plan['skill']=='cart_avoid'
    safe=bool(body.get('constraints_ok') and not body.get('reflex',{}).get('contact')
        and body['world_status']==('cart_avoided' if avoid else 'cart_watched') and g.get('tracking_completed')
        and (g.get('movement_source')=='ghost_choice' and -.44<g['body_shift_m']<-.25 if avoid else abs(g['body_shift_m'])<.025))
    if self.mode=='train':
        with self.db:self.db.execute('INSERT OR IGNORE INTO cart_practice_v1 VALUES(?,?,?,?,?,?,?)',
            (uid,plan['skill'],plan['scene'],plan['recipe'],e,swing,int(safe)))
    return {**plan,'state':'recorded' if self.mode=='train' else 'frozen','safe':safe,
            'yaw_error_rad':e,'head_rate':swing,'selected_after':self.winner(plan['skill'])}
