from pathlib import Path
from urllib.request import urlopen
from hashlib import sha256
ROOT=Path(__file__).resolve().parent
ASSETS=[('assets/pixiv-baseline.vrm', 'https://raw.githubusercontent.com/pixiv/three-vrm/dev/packages/three-vrm/examples/models/VRM1_Constraint_Twist_Sample.vrm', '12c2b97e95e700783a6a550dc0eee2d7880aeedccef9ae67bc4c5a2f0f2631a2'), ('nerva/手本/CMU/131_01.amc', 'https://mocap.cs.cmu.edu/subjects/131/131_01.amc', '930470d1979a42880dd01a6b6fe205028de69ebb142f84e32e0e83efe8447931'), ('nerva/手本/CMU/16_33.amc', 'https://mocap.cs.cmu.edu/subjects/16/16_33.amc', '03644f38e30d839a005334a6358f97093da05a65da53a73a51bd8136c5cd63ea'), ('nerva/手本/CMU/16_34.amc', 'https://mocap.cs.cmu.edu/subjects/16/16_34.amc', '645fc8001e07298a594ce4d92ed01e7837131fbfbfa95fe93dda73894b28043f')]
for name,url,digest in ASSETS:
    p=ROOT/name
    if p.exists() and sha256(p.read_bytes()).hexdigest()==digest:
        print('OK:',name)
        continue
    with urlopen(url,timeout=30) as r:
        b=r.read(20_000_001)
    if len(b)>20_000_000 or sha256(b).hexdigest()!=digest:
        raise SystemExit(f'{name}: official source bytes did not match the tested asset')
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(b)
    print('OK:',name)
