"""One local rehearsal session. IDs and direction checked before accepting a packet."""
import asyncio,json,secrets
from pathlib import Path
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

class CharacterPort:
    def __init__(self,folder):
        self.folder=folder
        self.secret=secrets.token_urlsafe(24)
        self.received={}
        self.send_last={}
        self.body_feedback={}
        self.link=None
        self.wakeup=asyncio.Event()
        self.resume_count=0
    async def __aenter__(self):
        self.server=await serve(self.peer,'127.0.0.1',0,max_size=1_000_000,ping_interval=None)
        port=self.server.sockets[0].getsockname()[1]
        path=self.folder/'local-character.json'
        tmp=path.with_suffix('.tmp')
        tmp.touch(mode=0o600,exist_ok=True)
        tmp.write_text(json.dumps({'url':f'ws://127.0.0.1:{port}/{self.secret}'}))
        tmp.replace(path)
        return self
    async def __aexit__(self,*args):
        (self.folder/'local-character.json').unlink(missing_ok=True)
        self.server.close()
        await self.server.wait_closed()
    async def peer(self,ws):
        if ws.request.path!='/'+self.secret or self.link is not None:
            await ws.close(code=1008)
            return
        self.link=ws
        try:
            async for text in ws:
                try:
                    obj=json.loads(text)
                    data=obj['data'];kind=obj['kind']
                    if not isinstance(data,dict) or 'step' not in data or int(data['step'])<0:continue
                except (TypeError,KeyError,ValueError):continue
                if kind=='resume':
                    self.resume_count+=1
                    for frame in self.send_last.values():await ws.send(frame)
                elif kind=='body_feedback':
                    seq=data.get('feedback_seq')
                    ident=data.get('id')
                    if isinstance(ident,str) and type(seq) is int and 1<=seq<=64:
                        self.body_feedback[(ident,seq)]=data
                        while len(self.body_feedback)>64:
                            self.body_feedback.pop(next(iter(self.body_feedback)))
                        self.wakeup.set()
                elif kind in ('seen','finish','stage_event','critique','motion_percept'):
                    self.received[kind]=data
                    self.wakeup.set()
        except ConnectionClosed:
            pass
        finally:
            self.link=None
    async def send(self,kind,data):
        message=json.dumps({'kind':kind,'data':data},ensure_ascii=False,allow_nan=False)
        self.send_last[kind]=message
        if self.link:
            from websockets.exceptions import ConnectionClosed
            try:await self.link.send(message)
            except ConnectionClosed:pass
    async def action_events(self, app, command, deadline):
        """Yield observations while a particular action is live; finish wins."""
        loop=asyncio.get_running_loop()
        limit=loop.time()+deadline
        last=0
        def same(frame):
            return (frame.get('id')==command['id'] and frame.get('step')==command['step'])
        while app.returncode is None and loop.time()<limit:
            self.wakeup.clear()
            result=self.received.get('finish',{})
            if same(result):
                yield 'finish',result
                return
            data=self.received.get('motion_percept',{})
            seq=data.get('seq')
            if same(data) and type(seq) is int and last<seq<=12:
                last=seq
                yield 'observation',data
                continue
            try:
                await asyncio.wait_for(self.wakeup.wait(),timeout=min(.30,max(.001,limit-loop.time())))
            except TimeoutError:
                pass
        raise TimeoutError(f'No matching body finish; Godot exit={app.returncode}')

    async def incoming(self,app,kind,match,deadline=120.):
        # An intentional short Ghost disconnect is not a failed take. No fabricated reply.
        loop=asyncio.get_running_loop()
        limit=loop.time()+deadline
        while app.returncode is None and loop.time()<limit:
            self.wakeup.clear()
            if (data:=self.received.get(kind)) is not None and match(data):return data
            try:await asyncio.wait_for(self.wakeup.wait(),timeout=min(.30,max(.001,limit-loop.time())))
            except TimeoutError:pass
        raise TimeoutError(f'No matching body {kind}; Godot exit={app.returncode}')
