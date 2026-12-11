extends "res://stage.gd"

var ipc := ""
var check_run := false
var state := {}
var elapsed := 0.0
var poll_time := 0.0
var sleep_amount := 0.0
var gaze_amount := 0.0
var cue_id := 0
var neutral := {}
var base_head := Quaternion.IDENTITY
var arm_ok := false
var constraints: Array = []
var visual_check := false
var visual_requested := false
const AXES := {"X":Vector3.RIGHT,"Y":Vector3.UP,"Z":Vector3.BACK,"PositiveX":Vector3.RIGHT,"NegativeX":Vector3.LEFT,
	"PositiveY":Vector3.UP,"NegativeY":Vector3.DOWN,"PositiveZ":Vector3.BACK,"NegativeZ":Vector3.FORWARD}


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size()!=2 or not load_body():
		get_tree().quit(2)
		return
	ipc=args[0]
	check_run=args[1]=="1"
	visual_check=args[1]=="2"
	if not load_constraints():
		get_tree().quit(6)
		return
	relax_arm("leftUpperArm","leftLowerArm")
	relax_arm("rightUpperArm","rightLowerArm")
	for k in indices:
		neutral[k]=rig.get_bone_pose_rotation(indices[k])
	base_head=neutral["head"]
	var old_alignment := min_sleeve_alignment()
	apply_constraints()
	var new_alignment := min_sleeve_alignment()
	print("VRM_SLEEVE_AIM: ", old_alignment," -> ", new_alignment)
	if new_alignment < 0.99:
		get_tree().quit(7)
		return
	var ly := p("leftHand").y
	var ry := p("rightHand").y
	arm_ok=ly<p("leftUpperArm").y-0.28 and ry<p("rightUpperArm").y-0.28
	print("ARMS_RELAXED=",arm_ok," hand heights=",ly,",",ry)
	if not arm_ok:
		get_tree().quit(4)
		return
	if not check_run:
		add_live_view()

func load_constraints() -> bool:
	var bytes := FileAccess.get_file_as_bytes("res://assets/pixiv-baseline.vrm")
	var header: Dictionary = JSON.parse_string(bytes.slice(20,20+bytes.decode_u32(12)).get_string_from_utf8())
	for n in header.nodes:
		var data: Dictionary=n.get("extensions",{}).get("VRMC_node_constraint",{}).get("constraint",{})
		for kind in data:
			var rule: Dictionary=data[kind]
			var dst:=rig.find_bone(str(n.name))
			var src:=rig.find_bone(str(header.nodes[int(rule.source)].name))
			if dst<0 or src<0:
				push_error("Unsupported constraint node: "+str(n.name))
				return false
			constraints.append({"kind":kind,"dst":dst,"src":src,"weight":float(rule.get("weight",1.0)),
				"axis":AXES.get(str(rule.get("aimAxis",rule.get("rollAxis","X"))),Vector3.RIGHT),
				"rest":rig.get_bone_pose_rotation(dst),"src_rest":rig.get_bone_pose_rotation(src)})
	return constraints.size()==14

func apply_constraints() -> void:
	rig.force_update_all_bone_transforms()
	for c in constraints:
		var dst:int=c.dst
		var src:int=c.src
		var rest:Quaternion=c.rest
		var src_rest:Quaternion=c.src_rest
		var axis:Vector3=c.axis
		var to_rotation:=rest
		if c.kind=="aim":
			var v:=rig.get_bone_global_pose(src).origin-rig.get_bone_global_pose(dst).origin
			var parent:=rig.get_bone_parent(dst)
			var parent_rot:=rig.get_bone_global_pose(parent).basis.get_rotation_quaternion() if parent>=0 else Quaternion.IDENTITY
			if v.length_squared()>0.00000001:
				var swing:=Quaternion((parent_rot*rest)*axis,v.normalized())
				to_rotation=parent_rot.inverse()*swing*parent_rot*rest
		elif c.kind=="roll":
			var local_delta:=rest.inverse()*rig.get_bone_pose_rotation(src)*src_rest.inverse()*rest
			var swing:=Quaternion(axis,local_delta*axis)
			to_rotation=rest*swing.inverse()*local_delta
		elif c.kind=="rotation":
			to_rotation=rest*src_rest.inverse()*rig.get_bone_pose_rotation(src)
		rig.set_bone_pose_rotation(dst,rest.slerp(to_rotation.normalized(),c.weight))
	rig.force_update_all_bone_transforms()

func min_sleeve_alignment() -> float:
	var quality:=1.0
	for c in constraints:
		if c.kind!="aim" or not rig.get_bone_name(c.dst).contains("TopsUpperArm"):
			continue
		var dst_trans:=rig.get_bone_global_pose(c.dst)
		var a:Vector3=dst_trans.basis*c.axis
		var b:Vector3=rig.get_bone_global_pose(c.src).origin-dst_trans.origin
		quality=minf(quality,a.normalized().dot(b.normalized()))
	return quality

func p(k: String) -> Vector3:
	return rig.get_bone_global_pose(indices[k]).origin

func relax_arm(upper: String, lower: String) -> void:
	var idx: int = indices[upper]
	var side := signf((p(lower)-p(upper)).x)
	var desired := Vector3(side*0.12,-1,0.04).normalized()
	var axis_delta := Quaternion((p(lower)-p(upper)).normalized(),desired)
	var parent_rot := rig.get_bone_global_pose(rig.get_bone_parent(idx)).basis.get_rotation_quaternion()
	rig.set_bone_pose_rotation(idx,parent_rot.inverse()*axis_delta*parent_rot*rig.get_bone_pose_rotation(idx))
	rig.force_update_all_bone_transforms()

func add_live_view() -> void:
	get_window().title="AKARI ｜ Ghostと仮義体・ライブ"
	var env_world := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode=Environment.BG_COLOR
	env.background_color=Color("#17232c")
	env.ambient_light_source=Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color=Color("#e1edff")
	env.ambient_light_energy=.8
	env_world.environment=env
	add_child(env_world)
	var lamp := DirectionalLight3D.new()
	add_child(lamp)
	lamp.rotation_degrees=Vector3(-32,-28,0)
	lamp.light_energy=1.55
	var floor := MeshInstance3D.new()
	var mesh := PlaneMesh.new()
	mesh.size=Vector2(12,12)
	var mat := StandardMaterial3D.new()
	mat.albedo_color=Color("#30404a")
	mesh.material=mat
	floor.mesh=mesh
	add_child(floor)
	var cam := Camera3D.new()
	add_child(cam)
	cam.position=Vector3(0,1.02,3.8)
	cam.look_at(Vector3(0,0.88,0))
	cam.fov=33
	var layer := CanvasLayer.new()
	add_child(layer)
	var panel := PanelContainer.new()
	panel.position=Vector2(24,24)
	layer.add_child(panel)
	var col := VBoxContainer.new()
	panel.add_child(col)
	info=Label.new()
	col.add_child(info)
	add_button(col,"静かな時間を進める",func(): cue("wait"))
	add_button(col,"声をかける（場面入力）",func(): cue("wake"))
	add_button(col,"新しい稽古",func(): cue("reset"))
	add_button(col,"正面／斜め",func():
		cam.position.x=1.8 if is_zero_approx(cam.position.x) else 0.0
		cam.look_at(Vector3(0,0.88,0)))

func cue(kind:String) -> void:
	cue_id+=1
	var file := FileAccess.open(ipc.path_join("cue.tmp"),FileAccess.WRITE)
	if file==null:
		return
	file.store_string(JSON.stringify({"command":kind,"id":cue_id}))
	file.close()
	DirAccess.rename_absolute(ipc.path_join("cue.tmp"),ipc.path_join("cue.json"))

func rotate_from_neutral(key:String,rx:float,ry:float,rz:float) -> void:
	var idx: int=indices[key]
	var parent:=rig.get_bone_parent(idx)
	var b:=rig.get_bone_global_pose(parent).basis.get_rotation_quaternion() if parent>=0 else Quaternion.IDENTITY
	var q:=Quaternion.from_euler(Vector3(rx,ry,rz))
	rig.set_bone_pose_rotation(idx,b.inverse()*q*b*neutral[key])

func _process(dt:float) -> void:
	if rig==null or not arm_ok:
		return
	elapsed+=dt
	poll_time+=dt
	if poll_time>.12:
		poll_time=0
		var parsed: Variant=JSON.parse_string(FileAccess.get_file_as_string(ipc.path_join("state.json")))
		if parsed is Dictionary:
			state=parsed
	var action:=str(state.get("action","starting"))
	var target:float={"drowsy":0.55,"sleep":1.0}.get(action,0.0)
	sleep_amount=lerpf(sleep_amount,target,1.0-exp(-3.5*dt))
	gaze_amount=lerpf(gaze_amount,1.0 if action=="scan" else 0.0,1.0-exp(-3.5*dt))
	var wave:=sin(elapsed*2.2)
	var tilt:=sleep_amount*(0.7+0.3*sin(elapsed*2.8)) if action=="drowsy" else sleep_amount
	rotate_from_neutral("chest",0.19*sleep_amount+0.016*sin(elapsed*2),0.10*gaze_amount*wave,0.025*sleep_amount)
	rotate_from_neutral("neck",0.13*tilt,0.11*gaze_amount*wave,0.02*sleep_amount)
	rotate_from_neutral("head",0.30*tilt,0.17*gaze_amount*wave,0.05*sleep_amount)
	rotate_from_neutral("leftEye",0.08*tilt,0.13*gaze_amount*wave,0)
	rotate_from_neutral("rightEye",0.08*tilt,0.13*gaze_amount*wave,0)
	rotate_from_neutral("leftUpperArm",0.12*sleep_amount,0,0.045*wave*sleep_amount)
	rotate_from_neutral("rightUpperArm",0.12*sleep_amount,0,-0.045*wave*sleep_amount)
	apply_constraints()
	if visual_check and not visual_requested and elapsed>2.0:
		visual_requested=true
		RenderingServer.frame_post_draw.connect(capture_visual, CONNECT_ONE_SHOT)
	if info!=null:
		info.text="AKARI ｜ Ghost → 仮義体　ライブ\n既存GhostのPC試作＋運動変換の試作\n\nGhostの選択：%s\n眠気：%.0f%%　注意：%.0f%%\n稽古内経過：%d 秒\n\n学習済み・自然さの合格版ではありません" % [action,100*float(state.get("sleepiness",0)),100*float(state.get("attention",0)),int(float(state.get("elapsed_ms",0))/1000)]
	if check_run:
		if action=="drowsy" and elapsed>1.6 and base_head.angle_to(rig.get_bone_pose_rotation(indices["head"]))>0.11:
			print("LIVE_POSE_PASS: Ghost drowsy -> changing live head pose; arms relaxed")
			get_tree().quit()
		elif elapsed>7:
			get_tree().quit(5)


func capture_visual() -> void:
	var image := get_viewport().get_texture().get_image()
	get_tree().quit(0 if image.save_png("res://runs/sleeve-verified.png")==OK else 8)
