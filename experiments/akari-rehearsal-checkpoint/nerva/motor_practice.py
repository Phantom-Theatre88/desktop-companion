"""Bounded, local NERVA practice. Ghost's goal is never selected here."""
import math

# Each recipe is a continuous controller setting, not a clip, target or pose.
# Tune whole-body coordination as a single candidate.
RECIPES = (
    {'gait': [.38,.19,.48], 'carry': 1., 'transition': 1.},
    {'gait': [.38,.22,.51], 'carry': .81, 'transition': 1.25},
    {'gait': [.40,.21,.46], 'carry': .90, 'transition': 1.12},
    {'gait': [.36,.21,.52], 'carry': .92, 'transition': 1.30},
    {'gait': [.37,.22,.52], 'carry': .84, 'transition': 1.28},
    {'gait': [.39,.21,.50], 'carry': .85, 'transition': 1.20},
    {'gait': [.36,.22,.54], 'carry': .80, 'transition': 1.30},
    {'gait': [.38,.21,.50], 'carry': .88, 'transition': 1.25},
)
RULE = 3  # Preserve older rounds; landing and handoff have changed.


class MotorPractice:
    def __init__(self, db, mode, version=None):
        self.db,self.mode=db,mode
        self.rule=RULE if version is None else version
        # 'off' is intentionally byte-for-byte read-only for existing Ghost DBs.
        if mode=='train':
            db.execute("""CREATE TABLE IF NOT EXISTS nerve_practice (
                    version INTEGER NOT NULL, trial TEXT PRIMARY KEY, scene TEXT NOT NULL,
                    recipe INTEGER NOT NULL, upper REAL, legs REAL, seconds REAL, safe INTEGER NOT NULL)""")
            db.commit()

    def history(self):
        if self.mode=='off' or not self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='nerve_practice'").fetchone():
            return []
        return self.db.execute(
            'SELECT scene,recipe,upper,legs,seconds,safe FROM nerve_practice WHERE version=?',(self.rule,)).fetchall()

    def champion(self, rows):
        pools={}
        for scene,i,u,l,t,safe in rows:
            pools.setdefault((scene,i),[]).append((u,l,t,safe))
        options=[]
        for i in range(1,len(RECIPES)):
            related=[(pools.get((scene,0),[]), tests) for (scene,k),tests in pools.items() if k==i]
            if len(related)<2 or any(not base or not all(st[-1] for st in base+test)
                                     for base,test in related):
                continue
            def avg(xs,k):return sum(x[k] for x in xs)/len(xs)
            ratios=[tuple(avg(test,k)/max(.00001,avg(base,k)) for k in range(3)) for base,test in related]
            # Don't make an elegant but late body, or improve arms at the cost of legs.
            if all(u<1.12 and l<1.12 and t<1.27 and .58*u+.42*l<.985 for u,l,t in ratios):
                options.append((sum(.58*u+.42*l for u,l,_ in ratios)/len(ratios),i))
        return min(options,default=(1.,0))[1]

    def propose(self, seen, reply):
        if self.mode=='off' or reply.get('intent')!='approach' or reply.get('object')!='fixture_label':
            return None
        detail=next((x for x in seen['visible'] if x.get('id')==reply['object']),None)
        if not detail or detail.get('route_observed')!='clear' or detail.get('detail')!='distant':
            return None
        d=float(detail['distance'])
        if not math.isfinite(d) or not 0.<d<20.:return None
        # Compare like with like in practice. The champion transfers to a
        # *different* context without learning there in frozen mode.
        scene=f"{seen.get('place','unknown')}:{round(d*16):d}"
        rows=self.history()
        champion=self.champion(rows)
        i=0 if self.mode=="baseline" else champion
        if self.mode=='train':
            here=[r for r in rows if r[0]==scene]
            tried={r[1] for r in here}
            bad={r[1] for r in rows if not r[-1]}
            for j in range(len(RECIPES)):
                if j not in tried and (j==0 or j not in bad):
                    i=j
                    break
            else:
                # Keep the running reference honest after initial exploration.
                # The usual run exploits the current winner; a scheduled
                # comparator can reveal drift and make a former winner lose.
                if len(here)%5==0:
                    i=0
                elif len(here)%7==0:
                    choices=[j for j in tried if j not in bad and j not in {0,champion}]
                    if choices:i=min(choices,key=lambda j:(sum(row[1]==j for row in here),j))
        return {'recipe':i,'scene':scene,'mode':self.mode,'baseline':0,'champion':champion,
                'settings':RECIPES[i]}

    def accept(self, plan, body, uid):
        if not plan:return {'state':'no-practice'}
        if body.get('id')!=uid:return {'state':'mismatch'}
        reading=body.get('practice_readback',{})
        motion=body.get('locomotion',{})
        if reading.get('recipe')!=plan['recipe']:return {'state':'no-readback',**plan}
        if self.rule>=7:
            applied=(motion.get('speed_m_s'),motion.get('stride_m'),motion.get('step_period_s'))
            if any(type(a) not in (int,float) or not math.isfinite(a) or abs(a-b)>.0001
                   for a,b in zip(applied,plan['settings']['gait'])):
                return {'state':'no-readback',**plan}
        if body.get('world_status') in ('body_unavailable','path_interrupted') or body.get('reflex',{}).get('contact'):
            return {'state':'excluded-environment',**plan}
        nums=(reading.get('upper'),reading.get('legs'),motion.get('travel_time_s'))
        if reading.get('samples',0)<12 or any(not isinstance(x,(float,int)) or not math.isfinite(x) or x<=0 for x in nums):
            return {'state':'no-readback',**plan}
        safe=(body.get('world_status')=='approached' and bool(motion.get('settled'))
              and bool(body.get('constraints_ok')) and 0<motion['footfalls']<=12
              and motion['support_error_m']<.008 and abs(motion['body_xyz'][2]-motion['desired_z'])<.018
              and abs(body['head_yaw']-body['requested_yaw'])<.19)
        if self.mode=='train':
            with self.db:
                self.db.execute('INSERT OR IGNORE INTO nerve_practice VALUES (?,?,?,?,?,?,?,?)',
                                (self.rule,uid,plan['scene'],plan['recipe'],*nums,int(safe)))
                if self.rule>=7:
                    self.db.execute('''DELETE FROM nerve_practice WHERE version=? AND trial IN (
                        SELECT trial FROM nerve_practice WHERE version=? ORDER BY rowid DESC LIMIT -1 OFFSET 512)''',
                        (self.rule,self.rule))
        return {**plan,'state':'recorded' if self.mode=='train' else 'frozen',
                'upper':nums[0],'legs':nums[1],'seconds':nums[2],'safe':safe,
                'selected_after':self.champion(self.history())}
