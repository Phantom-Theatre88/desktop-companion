extends PanelContainer
## Read-only observer. No outputs to Ghost, NERVA or the world.
const AXES:={"mood":"気分","affection":"愛着","curiosity":"好奇心","boredom":"退屈","sleepiness":"眠気","attention":"注意","comfort":"安心／警戒","social":"交流欲求"}
const COLORS:={"mood":"73d6ba","affection":"efb2d0","curiosity":"e7c687","boredom":"a3a9c3","sleepiness":"a7a6ee","attention":"80c5fc","comfort":"9bd3a3","social":"e6a887"}
const STAGES:={"conditions":"条件を受けた","observed":"新しい観測","choice":"Ghostが選択","result":"身体から結果","body_return":"身体からGhostに返った","finished":"稽古終了｜最後の状態"}
const ACTION:={"approach":"近づく","inspect":"観察する","acknowledge":"応じる","wait":"待つ","protective_hold":"体を守る","sleep":"休む","drowsy":"眠い","yield":"譲る","observe":"観察する","pause":"様子を見る","respond":"応じる","keep_goal":"作業を続ける","retreat":"戻る","proceed":"進む","cart_watch":"箱を見送る","cart_avoid":"箱を避ける"}
const BODY:={"interrupted_stop":"歩行から接地停止","resumed_motion":"進路が空き歩行再開","approached":"到達","observed":"観察","path_interrupted":"移動中断","idle":"動作なし","not_reached":"届かなかった","acknowledged":"応答","cart_avoided":"箱を避けた","cart_watched":"箱を見送った"}
const SENSES:={"vision":"視","hearing":"聴","touch":"触","smell":"嗅","taste":"味"}
var values:Dictionary={}
var bars:Dictionary={}
var previous:Dictionary={}
var starting:Dictionary={}
var seq:=-1
var take:=-1
var stage:Label
var subtitle:Label
var details:Label
var note:Label
var chosen:=""
var condition_hint:=""
var senses_label:=""
var last_kind:=""
var last_heart_change:=""
func flat(color:Color,r:int)->StyleBoxFlat:
	var x:=StyleBoxFlat.new()
	x.bg_color=color
	x.set_corner_radius_all(r)
	return x
func label(s:String,font_size:int,color:String)->Label:
	var n:=Label.new()
	n.text=s
	n.add_theme_font_size_override("font_size",font_size)
	n.add_theme_color_override("font_color",Color(color))
	return n
func _ready()->void:
	set_anchors_and_offsets_preset(Control.PRESET_TOP_RIGHT)
	offset_left=-302
	offset_right=-16
	offset_top=16
	offset_bottom=16
	mouse_filter=Control.MOUSE_FILTER_IGNORE
	var skin:=flat(Color("#111c27ed"),14)
	skin.border_color=Color("#375262")
	skin.set_border_width_all(1)
	for side in [SIDE_TOP,SIDE_BOTTOM,SIDE_LEFT,SIDE_RIGHT]:
		skin.set_content_margin(side,12.)
	add_theme_stylebox_override("panel",skin)
	var col:=VBoxContainer.new()
	col.add_theme_constant_override("separation",5)
	add_child(col)
	col.add_child(label("GHOST   /   心の調光盤",19,"#eef7fc"))
	stage=label("接続待ち｜値なし",13,"#79d8c2")
	col.add_child(stage)
	subtitle=label("実値 0–100  ／  Δ は今回の観測直前から",11,"#aabccb")
	col.add_child(subtitle)
	for key in AXES:
		var row:=HBoxContainer.new()
		row.add_theme_constant_override("separation",7)
		col.add_child(row)
		var title:=label(AXES[key],13,"#e6edf1")
		title.custom_minimum_size.x=72
		row.add_child(title)
		var bar:=ProgressBar.new()
		bar.show_percentage=false
		bar.custom_minimum_size=Vector2(80,6)
		bar.size_flags_horizontal=Control.SIZE_EXPAND_FILL
		bar.size_flags_vertical=Control.SIZE_SHRINK_CENTER
		bar.add_theme_stylebox_override("background",flat(Color("#2c3c4b"),3))
		bar.add_theme_stylebox_override("fill",flat(Color("#"+COLORS[key]),3))
		row.add_child(bar)
		bars[key]=bar
		var latest:=label("—",12,"#e6edf1")
		latest.custom_minimum_size.x=93
		latest.horizontal_alignment=HORIZONTAL_ALIGNMENT_RIGHT
		row.add_child(latest)
		values[key]=latest
	details=label("気分の平常値：—",12,"#aabccb")
	details.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
	col.add_child(details)
	note=label("感情ラベル：未判定",12,"#c6d7e2")
	note.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
	col.add_child(note)
func update_panel(data:Variant,online:bool)->void:
	if not online:
		stage.text=("未接続｜最後の受信値" if seq>=0 else "接続待ち｜値なし")
		return
	if not data is Dictionary:return
	if int(data.get("seq",-1))<=seq:
		stage.text="最新 #%d ｜ %s" % [take+1,str(STAGES.get(last_kind,last_kind))]
		return
	seq=int(data.seq)
	var lv:Dictionary=data.get("levels",{})
	var ex:Dictionary=data.get("extra",{})
	var kind:=str(data.get("kind",""))
	if take!=int(data.step):
		take=int(data.step)
		starting=lv.duplicate()
		previous=lv.duplicate()
		chosen=""
		condition_hint=""
		senses_label=""
	if ex.has("condition"):condition_hint=str(ex.condition)
	if ex.has("senses"):
		var parts:PackedStringArray=[]
		for x in ex.senses:parts.append(str(SENSES.get(x,x)))
		senses_label="観測："+("・".join(parts) if not parts.is_empty() else "なし")
	if ex.has("action"):
		var a:=str(ex.action)
		chosen=str(ACTION.get(a,a))
	stage.text="%02d  %s" % [take+1,str(STAGES.get(kind,kind))]
	var changed:PackedStringArray=[]
	for key in AXES:
		if not lv.has(key) or not starting.has(key):continue
		var shown:=100.*float(lv[key])
		var delta:=snappedf(shown-100.*float(starting[key]),.1)
		bars[key].value=shown
		values[key].text="%5.1f   %s" % [shown,("±0" if delta==0. else "%+.1f"%delta)]
		if absf(delta)>=.1:changed.append("%s %+.1f" % [AXES[key],delta])
		values[key].add_theme_color_override("font_color",Color("#e6edf1" if delta==0 else "#"+COLORS[key]))
	details.text="気分の平常値：%d   %s" % [roundi(100.*float(lv.get("usual_mood",0.))),senses_label]
	if not condition_hint.is_empty():details.text+="\n条件："+condition_hint
	if ex.has("environment"):details.text+="\n外の変化："+str(ex.environment)
	if ex.has("recognition"):details.text+="\n物の記憶："+str(ex.recognition)
	if not chosen.is_empty():details.text+="\n選択："+chosen
	var body_code:=str(ex.get("body",""))
	if not body_code.is_empty():details.text+="\n身体："+str(BODY.get(body_code,body_code))
	if kind=="body_return" and not changed.is_empty():
		last_heart_change="#%d %s" % [take+1," ／ ".join(changed)]
	note.text="最後に変わった実値：\n"+(last_heart_change if not last_heart_change.is_empty() else "まだ変化は観測されていません")
	last_kind=kind
	previous=lv.duplicate()
