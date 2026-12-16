"""Ghost's observation memory: noticing the same thing is not new evidence."""
import json
import math

def view(subject,heading):
    position=subject.get('relative_m')
    if (not isinstance(position,list) or len(position)!=3 or
            any(type(x) not in (int,float) or not math.isfinite(x) for x in position)):
        return None
    return {'relative_m':[round(x,2) for x in position], 'facing_deg':heading,
            'optics':subject.get('optics'), 'detail':subject.get('detail'),
            'route':subject.get('route_observed'), 'form':subject.get('visible_form')}

def same_view(a,b):
    if not a or not b:return False
    return (math.dist(a['relative_m'],b['relative_m'])<.09 and
            abs((a['facing_deg']-b['facing_deg']+180)%360-180)<12 and
            all(a[k]==b[k] for k in ('optics','detail','route','form')))

class ViewMemory:
    def __init__(self,db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS independent_view(
                         room TEXT, target TEXT, at_ms INTEGER, payload TEXT,
                         PRIMARY KEY(room,target))""")
    def previous(self,room,target):
        row=self.db.execute("SELECT payload FROM independent_view WHERE room=? AND target=?",
                            (room,target)).fetchone()
        return json.loads(row[0]) if row else None
    def observe(self,scene,command,physical,at):
        heading=scene.get('room_heading')
        if (heading is None or command['intent']!='inspect' or
            physical.get('constraints_ok') is not True or physical.get('world_status')!='observed'):
            return None
        subject=next((o for o in scene['visible'] if o['id']==command['object']),None)
        final=physical.get('inspection_view')
        if subject is None or not isinstance(final,dict):return None
        start=view(subject,heading)
        actual=view({**subject,**final},heading)
        if not actual:return None
        room,target=scene['place'],subject['id']
        last=self.previous(room,target) or {}
        # Movement of the object during the look is new evidence, not a repeat.
        again=same_view(last.get('view'),actual) and same_view(start,actual)
        verified=physical.get('inspected_detail')
        understanding={'marks_out_of_range':'marks_still_out_of_range',
                       'marks_in_range':'marks_in_range_not_transcribed'}.get(verified,'identity_and_use_not_established')
        state={'view':actual,'looks':min(50,last.get('looks',0)+1) if again else 1,
               'progress':'no_new_visual_evidence' if again else 'view_or_evidence_changed',
               'unresolved':understanding}
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO independent_view VALUES (?,?,?,?)",
                            (room,target,at,json.dumps(state,ensure_ascii=False)))
            self.db.execute("""DELETE FROM independent_view WHERE rowid IN
                (SELECT rowid FROM independent_view ORDER BY at_ms DESC,rowid DESC LIMIT -1 OFFSET 96)""")
        return state
    def current(self,scene):
        heading=scene.get('room_heading')
        if heading is None:return []
        result=[]
        for subject in scene['visible']:
            previous=self.previous(scene['place'],subject['id'])
            if not previous:continue
            current=view(subject,heading)
            same=same_view(previous['view'],current)
            result.append({'object':subject['id'],'looks_from_same_view':previous['looks'] if same else 0,
                           'status':previous['progress'] if same else 'current_view_differs',
                           'previous_unresolved':previous['unresolved']})
        return result[:8]

