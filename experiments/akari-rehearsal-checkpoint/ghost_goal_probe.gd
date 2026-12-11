extends "res://live_stage.gd"
# WORLD provides only observable objects and geometry, not an assigned purpose.
var dir:String
var step:=0
var phase:=0
var timer:=0.
var objects:Dictionary={}
var received:Dictionary={}
var rest_world:=Quaternion.IDENTITY
var peak_yaw:=0.
var peak_pitch:=0.
var first_yaw:=0.
var first_yaw_done:=false
var aim_eye:=0.
var aim_neck:=0.
var aim_head:=0.
var aim_torso:=0.
var body_clock:=0.
var gesture_peak:=0.
var trial_count:=5
var world_layout:=""
var view_only:=false
var capture_review:=false
var captured:=0
var object_markers:Dictionary={}
var custom_world:Dictionary={}
var features:Dictionary={}
func _ready() -> void:
	var args:=OS.get_cmdline_user_args()
	if not args.size() in [3,4] or not load_body() or not load_constraints():
		get_tree().quit(2)
		return
	dir=args[0]
	world_layout=args[1]
	trial_count=int(args[2])
	relax_arm("leftUpperArm","leftLowerArm")
	relax_arm("rightUpperArm","rightLowerArm")
	for k in indices:
		neutral[k]=rig.get_bone_pose_rotation(indices[k])
	apply_constraints()
	rest_world=rig.get_bone_global_pose(indices["head"]).basis.get_rotation_quaternion()
	var left:=Vector3(-.9,1.2,1.3)
	var right:=Vector3(.8,1.2,1.4)
	if world_layout=="independent-variation":
		left.x*=1.22
		right.z*=1.20
	objects={"paper":left,"lamp":right}
	if world_layout=="social" or world_layout.begins_with("living"):
		objects["visitor"]=Vector3(.22,1.2,1.12)
	if world_layout.begins_with("living"):
		objects["unlabeled_card"]=Vector3(.55,1.38,1.4)
		objects["unlabeled_switch"]=Vector3(-.64,1.26,1.48)
	if world_layout=="custom":
		if args.size()!=4:
			get_tree().quit(7)
			return
		var raw:Variant=JSON.parse_string(FileAccess.get_file_as_string(args[3]))
		if not raw is Dictionary or not raw.has("place") or not raw.get("objects") is Array:
			get_tree().quit(8)
			return
		custom_world=raw
		objects.clear()
		for item in raw.objects:
			var pos:Array=item.position
			objects[str(item.id)]=Vector3(float(pos[0]),float(pos[1]),float(pos[2]))
			features[str(item.id)]=item
	if world_layout in ["living-visible","living-review"]:
		view_only=true
		capture_review=world_layout=="living-review"
		add_live_view()
		get_window().title="AKARI ｜ Ghost ローカル稼古場"
		var col:VBoxContainer=info.get_parent()
		for child in col.get_children():
			if child!=info and (not child is Button or child.text!="正面／斜め"):
				child.queue_free()
		for key in objects:
			var marker:=MeshInstance3D.new()
			var ball:=SphereMesh.new()
			ball.radius=.06
			ball.height=.12
			marker.mesh=ball
			marker.position=objects[key]
			add_child(marker)
			object_markers[key]=marker
func write(name:String,payload:Dictionary) -> void:
	var f:=FileAccess.open(dir.path_join(name+".tmp"),FileAccess.WRITE)
	if f==null:
		get_tree().quit(3)
		return
	f.store_string(JSON.stringify(payload))
	f.close()
	DirAccess.rename_absolute(dir.path_join(name+".tmp"),dir.path_join(name+".json"))
func read(name:String) -> Variant:
	var path:=dir.path_join(name+".json")
	return JSON.parse_string(FileAccess.get_file_as_string(path)) if FileAccess.file_exists(path) else null
func object_is_visible(key:String,mid_motion:=false)->bool:
	if world_layout=="custom":
		var props:Dictionary=features[key]
		var unavailable:Array=props.get("invisible_at",[])
		for tick in unavailable:
			if step==int(tick):return false
		if mid_motion:
			for tick in props.get("occluded_during",[]):
				if step==int(tick):return false
		return true
	# World events depend only on the room clock. No action is specified.
	if world_layout.begins_with("living"):
		var slot:=step%10
		if slot==8 or slot==9:return false
		if key=="visitor":return slot==0 or slot==1 or slot==5 or slot==7
		if key=="unlabeled_card":return slot==2 or slot==3
		if key=="unlabeled_switch":return slot==5 or slot==6
		if key=="lamp":return not (slot==4 or (slot==3 and mid_motion))
		return true
	# A fixture moves between observer and the lamp, independently of Ghost's choice.
	return not (key=="lamp" and world_layout=="occluder" and (step==2 or (step==1 and mid_motion)))
func _process(dt:float) -> void:
	timer+=dt
	if phase==0:
		if timer<(1.4 if view_only else .2):
			return
		var percepts:Array=[]
		for k in objects:
			var shown:=object_is_visible(str(k))
			if view_only:
				object_markers[k].visible=shown
			if shown:
				var p0:Vector3=objects[k]
				var config:Dictionary=features.get(k,{})
				percepts.append({"id":k,"visibility":"visible","distance":p0.length(),
					"brightness":config.get("brightness",.8 if k=="lamp" else .50),
					"kind":config.get("kind","person" if k=="visitor" else "item"),
					"identity":config.get("identity","visit-avatar-A" if k=="visitor" else null),
					"meaning_unknown":bool(config.get("meaning_unknown",str(k).begins_with("unlabeled_")))})
		var place:="rehearsal-room" if (world_layout=="social" or world_layout.begins_with("living")) else "workroom"
		if world_layout=="goal-annex":place="annex"
		if world_layout=="custom":place=str(custom_world.place)
		write("seen",{"step":step,"place":place,"visible":percepts,"cue":null})
		phase=1
		timer=0.
		return
	if phase==1:
		var command:Variant=read("intent")
		if command is Dictionary and int(command.step)==step:
			received=command
			if view_only:
				var label:=str(received.get("intent",""))+" / "+str(received.get("object",""))
				info.text="AKARI ｜ ゴースト
実演 "+str(step+1)+"
意図 "+label+"

"+str(received.get("stage_status",""))
			phase=2
			peak_yaw=0.
			peak_pitch=0.
			first_yaw=0.
			first_yaw_done=false
			gesture_peak=0.
			captured=0
			timer=0.
		elif timer>12:
			get_tree().quit(4)
		return
	if phase==2:
		var target:=str(received.get("object",""))
		var available:=objects.has(target) and object_is_visible(target,timer>.28)
		var requested:=0.
		if available:
			var v:Vector3=objects[target]
			requested=atan2(v.x,v.z)
		body_clock+=dt
		var quality:float=clampf(float(received.get("expression_energy",1.0)),.70,1.20)
		# Targets persist across observation packets. Eye leads neck/head, and chest follows.
		# The Character holds the achieved pose if Ghost continues the same purpose.
		aim_eye=lerpf(aim_eye,requested,1.-exp(-16.0*dt))
		aim_neck=lerpf(aim_neck,aim_eye,1.-exp(-11.0*dt))
		aim_head=lerpf(aim_head,aim_eye,1.-exp(-13.0*dt))
		aim_torso=lerpf(aim_torso,aim_neck,1.-exp(-6.0*dt))
		rotate_from_neutral("leftEye",0,aim_eye*.24,0)
		rotate_from_neutral("rightEye",0,aim_eye*.24,0)
		rotate_from_neutral("neck",0,aim_neck*.32,0)
		var nod:=0.
		if str(received.intent)=="acknowledge" and available:
			nod=.18*quality*smoothstep(.12,.30,timer)*(1.-smoothstep(.38,.65,timer))
		# A live expression request accompanies the original fact payload.
		var kinds:Array=received.get("speech",[])
		var gesture:=str(kinds[0].get("gesture","")) if not kinds.is_empty() else ""
		var envelope:=smoothstep(0.08,0.32,timer)*(1.-smoothstep(0.38,0.64,timer))
		var gesture_tilt:=0.
		if gesture=="consider":
			gesture_tilt=.087*envelope
		elif gesture=="open":
			gesture_tilt=-.106*envelope
		elif gesture=="acknowledge":
			gesture_tilt=.048*envelope
		rotate_from_neutral("head",nod,aim_head*.46,gesture_tilt)
		var without_style:Quaternion=rig.get_bone_pose_rotation(indices["head"])
		if gesture_tilt!=0.:
			rotate_from_neutral("head",nod,aim_head*.46,0.)
			without_style=rig.get_bone_pose_rotation(indices["head"])
			rotate_from_neutral("head",nod,aim_head*.46,gesture_tilt)
			gesture_peak=maxf(gesture_peak,without_style.angle_to(rig.get_bone_pose_rotation(indices["head"])))
		rotate_from_neutral("chest",.012*sin(body_clock*5.0),aim_torso*.18,0)
		apply_constraints()
		var head_now:=rig.get_bone_global_pose(indices["head"]).basis.get_rotation_quaternion()
		var actual_vec:Vector3=(head_now*rest_world.inverse())*Vector3.FORWARD
		peak_pitch=maxf(peak_pitch,absf(asin(clampf(actual_vec.y,-1.,1.))))
		var yaw:=Vector3.FORWARD.signed_angle_to(Vector3(actual_vec.x,0,actual_vec.z).normalized(),Vector3.UP)
		if not first_yaw_done and timer>.08:
			first_yaw_done=true
			first_yaw=yaw
		if absf(yaw)>absf(peak_yaw):
			peak_yaw=yaw
		if capture_review and captured<4 and timer>[.08,.29,.57,.92][captured]:
			var fname:="visual-%03d-%d.png" % [step,captured]
			captured+=1
			RenderingServer.frame_post_draw.connect(func():
				get_viewport().get_texture().get_image().save_png(dir.path_join(fname)),CONNECT_ONE_SHOT)
		if timer>=(1.10 if view_only else .66):
			var status:="idle"
			if target!="":
				status="occluded" if not available else ("observed" if absf(yaw-requested)<.18 else "not_aligned")
			if str(received.intent)=="acknowledge" and status=="observed":
				status="acknowledged" if peak_pitch>.08 else "not_aligned"
			var fact_receipts:Array=[]
			var spoken_lines:Array=[]
			for packet in received.get("speech",[]):
				var payload:=str(packet.canonical_facts)
				var parsed:Variant=JSON.parse_string(payload)
				if parsed is Array:
					for fact in parsed:
						spoken_lines.append(str(fact.statement))
					fact_receipts.append({"request_id":packet.id,"observed_sha256":payload.sha256_text(),"tone":packet.tone,"gesture":packet.get("gesture",""),"gesture_peak_rad":gesture_peak})
			if view_only and not spoken_lines.is_empty():
				info.text+="\n\n"+("\n".join(spoken_lines))
			write("finish",{"step":step,"id":received.id,"object":target,"world_status":status,
				"head_yaw":yaw,"first_yaw":first_yaw,"peak_yaw":peak_yaw,"peak_pitch":peak_pitch,"requested_yaw":requested,
				"fact_receipts":fact_receipts,"constraints_ok":min_sleeve_alignment()>.99})
			phase=3
			timer=0.
		return
	if phase==3:
		var ack:Variant=read("ack")
		if ack is Dictionary and int(ack.step)==step:
			step+=1
			if trial_count>0 and step>=trial_count:
				get_tree().quit()
			else:
				phase=0
				timer=0.
			return
		if timer>12:
			get_tree().quit(6)
