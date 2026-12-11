"""Ghost's own evidence-based growth. Only verified experience, not Brain or presets.
Calibration is local and provisional; no new personality LOCK.
"""
from learning import MSEC_DAY

class Growth:
    def __init__(self,memory):
        self.memory=memory
        self.db=memory.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS heart_training(
            day INTEGER PRIMARY KEY, supportive INTEGER NOT NULL, difficult INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS heart_disposition(
            id INTEGER PRIMARY KEY CHECK(id=1), mood REAL NOT NULL, processed_day INTEGER);
        INSERT OR IGNORE INTO heart_disposition VALUES(1,.60,NULL);
        CREATE TABLE IF NOT EXISTS meaning_review(
            episode TEXT PRIMARY KEY REFERENCES episodes(event_id),
            evidence_count INTEGER NOT NULL, latest_ms INTEGER NOT NULL,
            resolved_ms INTEGER);
        """)
    @staticmethod
    def day(at):return (at+9*3600*1000)//MSEC_DAY
    def baseline(self,at):
        today=self.day(at)
        mood,known=self.db.execute('SELECT mood,processed_day FROM heart_disposition WHERE id=1').fetchone()
        if known is not None and today <= known+1:return mood
        added=False
        for day,plus,minus in self.db.execute(
              'SELECT * FROM heart_training WHERE day>? AND day<? ORDER BY day',
              (-1 if known is None else known,today)).fetchall():
            added=True
            directional_days=0
            for n,p,m in self.db.execute(
                    'SELECT * FROM heart_training WHERE day BETWEEN ? AND ?',(day-13,day)):
                if (plus-minus)*(p-m)>0:directional_days+=1
            if plus+minus>=2 and directional_days>=3:
                impulse=.006*(plus-minus)/(plus+minus)
                mood=max(.48,min(.72,mood+impulse))
        if added or known is None:
            with self.db:
                self.db.execute('UPDATE heart_disposition SET mood=?,processed_day=? WHERE id=1',(mood,today-1))
                self.db.execute('DELETE FROM heart_training WHERE day<?',(today-15,))
        return mood
    def learn_outcome(self,at,outcome):
        if outcome not in ('positive','adverse'):return
        day=self.day(at)
        with self.db:
            self.db.execute('''INSERT INTO heart_training(day,supportive,difficult) VALUES(?,?,?)
                ON CONFLICT(day) DO UPDATE SET supportive=min(12,supportive+excluded.supportive),
                difficult=min(12,difficult+excluded.difficult)''',
                (day,int(outcome=='positive'),int(outcome=='adverse')))
    def obstruction_episode(self,subject,room):
        kind='self_goal_outcome:'+subject
        return self.db.execute('''SELECT e.event_id,e.occurred_ms,r.evidence_count,r.resolved_ms
                              FROM episodes e LEFT JOIN meaning_review r ON e.event_id=r.episode
                              WHERE e.kind=? AND e.situation=? AND e.outcome='adverse'
                              ORDER BY e.occurred_ms DESC,e.event_id DESC LIMIT 1''',(kind,room)).fetchone()
    def interpret(self,subject,room,at,result,completed):
        row=self.obstruction_episode(subject,room)
        if not row or not (completed and result=='observed') or at<=row['occurred_ms']:return
        event=row['event_id']
        if row['resolved_ms'] is not None:return
        count=(row['evidence_count'] or 0)+1
        with self.db:
            self.db.execute('''INSERT INTO meaning_review VALUES(?,?,?,?)
                ON CONFLICT(episode) DO UPDATE SET evidence_count=excluded.evidence_count,
                latest_ms=excluded.latest_ms,resolved_ms=excluded.resolved_ms''',
                (event,count,at,at if count>=2 else None))
            if count>=2:
                self.db.execute('INSERT INTO interpretations(event_id,at_ms,text) VALUES (?,?,?)',(
                    event,at,'あとで同じ場所・対象を二度確認できた。以前に視界が途切れた事実は残るが、見えない状態が続くとは限らない。遮蔽の原因は不明。'))
    def understanding(self,subject,room,at):
        row=self.obstruction_episode(subject,room)
        if not row or row['occurred_ms']>at:return None
        if row['resolved_ms'] is not None and row['resolved_ms']<=at:return 'revisable_obstruction'
        if row['evidence_count']:return 'revisiting_obstruction'
        return 'unexplained_obstruction'
