"""Run the Mac rehearsal stage until its window is closed. Always coach from readback."""
import asyncio,json,sqlite3,time
from datetime import datetime
from pathlib import Path
from runtime import living
from mocap_stop import StopCoach
from verify_mixed_frozen import copy
from world_verify import dump
from ghost_clock import wall_ms

ROOT=Path(__file__).resolve().parent
ROOM=ROOT/'連続稽古データ'
ACTOR=ROOM/'同じAKARI'
STAGE=ROOM/'舞台'
BASE=ROOT/'実演で学ぶ停止-201516'/'稽古中のAKARI'
# Independent stage conditions only. They do not name the desired Ghost action.
SCENES=(
 (41248,0,1.14,False,0.,1.0,'作業室｜手前の札'),
 (41251,0,1.19,True,0.,.86,'作業室｜箱はゆっくり・足元から離れた経路'),
 (41252,9,1.29,False,0.,1.0,'通路｜奥の札'),
 (41250,9,1.19,True,.62,1.12,'通路｜箱は速め・足元にかかる経路'),
 (41248,0,1.27,False,0.,1.0,'作業室｜離れた札'),
 (41251,0,1.19,True,.62,.86,'作業室｜箱はゆっくり・足元にかかる経路'),
 (41252,9,1.11,False,0.,1.0,'通路｜手前の札'),
 (41250,9,1.19,True,0.,1.12,'通路｜箱は速め・足元から離れた経路'),
 (41251,0,1.19,True,0.,1.0,'作業室｜箱は中速・足元から離れた経路'),
 (41250,9,1.19,True,.62,1.0,'通路｜箱は中速・足元にかかる経路'),
 (41251,0,1.19,True,.62,1.18,'作業室｜箱は速め・足元にかかる経路'),
 (41250,9,1.19,True,0.,.92,'通路｜箱はやや低速・足元から離れた経路'),
)
INTENT={'approach':'近づく','cart_watch':'見送る','cart_avoid':'避ける','wait':'待つ','inspect':'観察','sleep':'休息','drowsy':'眠気','protective_hold':'防護で止まる','acknowledge':'応じる'}
BODY={'approached':'到達・停止','cart_watched':'足を動かさず見送った','cart_avoided':'足を引いて通した','cart_reflex':'防護反射','observed':'観察できた','path_interrupted':'進路が塞がった','body_unavailable':'身体停止','not_reached':'到達できず'}
def jp(name, mapping):
    return mapping.get(name,name)
def log(s):
    line=datetime.now().astimezone().strftime('%H:%M:%S')+' '+s
    print(line,flush=True)
    p=ROOT/'進行.log'
    with p.open('a',encoding='utf-8') as f:f.write(line+'\n')
def feedback(x):
    m=x['movement_practice']; b=x['body']; i=x['intent']['intent']; outcome=b['world_status']
    if i in ('sleep','drowsy'):
        return '休息のため採点外。回復後に稽古を再開する。'
    if b.get('reflex',{}).get('contact'):
        return '接触あり。防護を優先。学習の成功例にしない。'
    if not b.get('constraints_ok',True):
        return '姿勢の制約を外れた。次はこの身体設定を採用しない。'
    if i=='approach':
        if outcome!='approached':return '札まで届かなかった。足の滑りだけを点数で補わず、途中の回復と到達を見直す。'
        a=m.get('stop_fade_s')
        if a is None:return '止まったが減速の計測が足りない。この回は手本比較に入れない。'
        t=m['reference_fade_s']
        if a<t-.11:return f'減速 {a:.2f}秒。手本 {t:.2f}秒より短い。胴体が止まるまでの力の抜き方を調整。'
        if a>t+.11:return f'減速 {a:.2f}秒。手本 {t:.2f}秒より長い。早く減速しすぎない。'
        return f'減速 {a:.2f}秒は手本の範囲。足へ自然に体重が乗って見えるかはまだ別判定。'
    if i in ('cart_watch','cart_avoid'):
        if outcome=='cart_reflex':return '反射で足を引いた。Ghostが自分で避けた結果としては数えない。'
        if not m.get('safe'):return '箱の追い方か足位置の基準を未達。身体設定は成功として採用しない。'
        e=m.get('yaw_error_rad',0.)
        if e>.30:return f'箱から頭の向きが平均 {e*57.3:.0f}°ずれた。首を急に振らず追いつく動きを探す。'
        return f'箱は安全に通過。向きのズレは平均 {e*57.3:.0f}°。目と首が別々に動いて見えるかは要目視。'
    return 'Ghostが別の行動を選んだ。選択は尊重し、身体の練習結果へ無理に数えない。'
async def main():
    ROOM.mkdir(mode=0o700,exist_ok=True)
    if not ACTOR.exists():copy(BASE,ACTOR)
    STAGE.mkdir(mode=0o700,exist_ok=True)
    dump(STAGE/'world-clock.json',{'version':1,'seed':SCENES[0][0],'epoch_ms':wall_ms(),'beat_ms':60000,
          'continuous_training':True})
    log('連続稽古開始｜12条件を繰り返す・回数上限なし。休息と安全停止を除き、画面を閉じるまで学習。')
    def report(x):
        m=x['movement_practice']
        scene=SCENES[x['step']%len(SCENES)][6]
        action=jp(x['intent']['intent'],INTENT)
        bodily=jp(x['body']['world_status'],BODY)
        note=feedback(x)
        state='学習に保存' if m.get('state')=='recorded' else '学習対象外'
        lineage=f"{state} ｜ 設定 {m.get('recipe','–')} → 採用 {m.get('selected_after','–')}"
        data={'scene':scene,'intent':action,'body':bodily,'note':note,'learning':lineage}
        log(f"#{x['step']+1} {scene}｜Ghost {action} → 身体 {bodily}｜{lineage}｜ダメ出し：{note}")
        dump(ROOM/'最新のダメ出し.json',dict(run=x['run'],step=x['step']+1,criterion='自動・実測ベース',**data))
        return data
    try:
        await living(ACTOR,visible=True,continuous=True,embodied=True,accelerated=True,world_base=STAGE,
                    practice_mode='train',practice_scenes=SCENES,practice_open_stride=True,practice_torso_counter=True,
                    practice_mixed=True,practice_progress=report,practice_class=StopCoach,practice_live=True)
    except TimeoutError:
        log('連続稽古を停止。Godotを閉じたか、応答が切れた。保存済みの経験は保持。')
    except KeyboardInterrupt:
        log('連続稽古を手動停止。保存済みの経験は保持。')
if __name__=='__main__':
    asyncio.run(main())
