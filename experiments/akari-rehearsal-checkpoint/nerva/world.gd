extends "res://live_stage.gd"
# WORLD provides only observable objects and geometry, not an assigned purpose.
var dir:String
const Motor=preload("res://nerva/motor.gd")
var motor:RefCounted
const SpeechActor=preload("res://nerva/speech_actor.gd")
var voice:Node
var mouth_review:=false
var speech_frames:Array=[]
const Approach=preload("res://nerva/approach_motor.gd")
const HeartHUD=preload("res://nerva/heart_hud.gd")
var heart_hud:Control
var heart_gate:=false
var daily_motion_seq:=0
var daily_motion_key:=""
var daily_motion_observed_at:=0.
var daily_motion_revision:Dictionary={}
var daily_motion_guard:=false
var body_feedback_seq:=0
var body_feedback_rows:Array=[]
var body_blocked_motion:Dictionary={}
var body_last_speed:=0.
var body_was_stopped:=false
const DETAIL_ITEM:="fixture_label"
const CART:="crossing_cart"
var approach:RefCounted
var approach_trace:Array=[]
var approach_t:=0.
var last_body_result:=""
var withdrawal:RefCounted
var cart_held_x:=-.72
var cart_last_beat:=-1
var cart_reacted:=false
var reflex:Dictionary={}
var cart_seen:=false
var cart_motion_seen:=false
var cart_visible_beat:=-1
var cart_follow_trace:Array=[]
var cart_follow_next:=0.
var cart_start_z:=0.
var cart_notice_ms:=0
var cart_decision_ms:=0
var processed_cart_beat:=-2
var gaze_pitch:=0.


const ACTION_NAMES:={"cart_watch":"箱を見送り、その場にいる","cart_avoid":"箱を見ながら避ける","approach":"近づく","inspect":"観察する","acknowledge":"応じる","wait":"待つ",
	"sleep":"休む","drowsy":"眠気で休む","protective_hold":"体を守る"}
const RESULT_NAMES:={"cart_avoided":"視線を保って回避","cart_watched":"視線を保って見送り","cart_reflex":"反射で回避","cart_not_tracked":"追視を確認できず","approached":"到達","path_interrupted":"進路が塞がり中断","not_reached":"届かなかった",
	"body_unavailable":"身体停止中","observed":"観察できた","idle":"対象なし","occluded":"視界が遮られた",
	"stepped":"身体を動かした","not_aligned":"向き切れなかった","acknowledged":"応答できた"}
var socket:WebSocketPeer
var motor_on:=true
var ghost_switch:=true
var body_on:=true
var hip_origin_x:=0.
var convergence_yaw:=0.
var convergence_pitch:=0.
var mailbox:Dictionary={}
var link_down:=true
var socket_retry:=0.
var port_url:=""
var reconnects:=0
var heartbeat_next:=0
func poll_socket()->void:
	var now:=Time.get_ticks_msec()/1000.
	if not ghost_switch:
		if socket:socket.poll()
		link_down=true
		return
	if not socket or socket.get_ready_state()==WebSocketPeer.STATE_CLOSED:
		link_down=true
		if now<socket_retry:return
		socket_retry=now+.30
		var name:=dir.path_join("local-character.json")
		if not FileAccess.file_exists(name):return
		var config:Variant=JSON.parse_string(FileAccess.get_file_as_string(name))
		if not config is Dictionary:return
		var new_url:=str(config.url)
		if port_url!="" and port_url!=new_url:
			voice.end("disconnected")
			step=0
			phase=0
			timer=0.
			mailbox.clear()
			free_latest.clear()
			received.clear()
		port_url=new_url
		socket=WebSocketPeer.new()
		socket.inbound_buffer_size=1_048_576
		socket.outbound_buffer_size=1_048_576
		if socket.connect_to_url(port_url)!=OK:return
	socket.poll()
	if socket.get_ready_state()!=WebSocketPeer.STATE_OPEN:
		link_down=true
		return
	if link_down:
		reconnects+=1
		link_down=false
		socket.send_text(JSON.stringify({"kind":"resume","data":{"step":step,"phase":phase,"retry":reconnects}}))
	while socket.get_available_packet_count()>0:
		var msg:Variant=JSON.parse_string(socket.get_packet().get_string_from_utf8())
		if msg is Dictionary and msg.has("kind") and msg.get("data") is Dictionary:
			mailbox[msg.kind]=msg.data
var learned_gait:Dictionary={}
const PracticeReadback=preload("res://nerva/practice_readback.gd")
var practice_meter:RefCounted
var training_plan:Dictionary={}
var movement_carry:=1.
var practice_demo:=false
var demo_ready:=false
var demo_button:Button
var drill_scenes:Array=[]
var drill_rounds:=0
var drill_scene:=-1
var drill_stats:Dictionary={}
var drill_coach_label:Label
var drill_live_scene:=""
var drill_start:Vector3
var drill_ended:=false
var drill_rest_until:=0
var look_at_feet:=false
var drill_jointed_arms:=false
var drill_open_stride:=false
var drill_torso_counter:=false
var drill_mixed:=false
var drill_box_scene:=false
var encounter_mode:=""
var encounter_sample:Dictionary={}
var encounter_room:=""
var encounter_first_block:=-1.
var encounter_block_z:=0.
var timely_replan:=false
var frozen_review:=false
var brain_learning:=false
var coupled_rehearsal:=false
var coupled_seq:=0
var coupled_done_seq:=0
var coupled_signature:=""
var coupled_previous_z:=0.
var coupled_start_z:=0.
var coupled_crossing:=0.
var coupled_motion_enabled:=false
var coupled_history:Array=[]
var coached_course:=false
var course_debug:=-1
var crossing_side:=1.
var crossing_delay:=.22
var crossing_depth:=.80
var crossing_rate:=.23
var thought_trial:=false
var thought_wait_start:=0
var partner_active:=false
var partner_need:=0.
var partner_urgency:=0.
var partner_window:=0.
var partner_fate:=""
var partner_mark:=0.
var partner_received_signal:=false
var partner_body_signal_s:=-1.
var unfamiliar_mode:=""
var unfamiliar_shift:=1.02
var unfamiliar_changed:=false
var unfamiliar_interlock:=""
var unfamiliar_prop:MeshInstance3D
var unfamiliar_lamp:StandardMaterial3D
var unfamiliar_z_at_change:=0.
var unfamiliar_actor_name:=""
var scope_mode:=""
var scope_start_z:=0.
var scope_started:=false
var scope_back:RefCounted
var scope_back_started:=false
var scope_peak_z:=0.
var scope_guard:=false
var scope_forward_readback:Dictionary={}
var replan_sent:=-1.
var replan_received:=-1.
var revision:Dictionary={}
var revised_nod:=0.
var revised_look:=999.
var revised_pitch_start:=0.
var feet_demo:=false

func switch_foot_view()->void:
	for child in get_children():
		if child is Camera3D:
			if look_at_feet:
				child.position=Vector3(-1.35,.36,1.38)
				child.look_at(Vector3(0.,.15,.42))
				child.fov=29.
			else:
				child.position=Vector3(-2.95,1.30,3.20)
				child.look_at(Vector3(0.,.85,.52))
				child.fov=35.

func stage_drill()->void:
	if autonomous_layout:return
	if drill_scenes.is_empty() or drill_scene==step:return
	drill_scene=step
	coupled_seq=0
	coupled_done_seq=0
	coupled_signature=""
	coupled_crossing=0.
	coupled_motion_enabled=false
	coupled_history.clear()
	body_feedback_seq=0
	body_feedback_rows.clear()
	body_blocked_motion.clear()
	body_last_speed=0.
	body_was_stopped=false
	var scene:Array=drill_scenes[step%drill_scenes.size()]
	if coached_course:
		var meta:Dictionary=scene.back() if scene.back() is Dictionary else {}
		coupled_rehearsal=meta.has("crossing")
		var geometry:Dictionary=meta.get("crossing",{})
		crossing_side=float(geometry.get("side",1.))
		crossing_delay=float(geometry.get("delay",.22))
		crossing_depth=float(geometry.get("depth",.80))
		crossing_rate=float(geometry.get("rate",.23))
	drill_live_scene=str(scene[6]) if scene.size()>6 else ""
	ledger.seed=int(scene[0])
	var uses_box:=drill_mixed and scene.size()>3 and bool(scene[3])
	drill_box_scene=uses_box
	var mode:=str(scene[7]) if scene.size()>7 else ""
	var follow:=mode=="follow"
	if not follow:
		encounter_mode=mode
	encounter_room=str(scene[8]) if scene.size()>8 else ""
	unfamiliar_mode=encounter_mode if encounter_mode.begins_with("unfamiliar-") else ""
	unfamiliar_changed=false
	unfamiliar_interlock=""
	unfamiliar_z_at_change=0.
	unfamiliar_shift=1.02+float(scene[9]) if not unfamiliar_mode.is_empty() else 1.02
	unfamiliar_actor_name="unknown-observer-%s"%encounter_room
	if unfamiliar_prop:unfamiliar_prop.visible=not unfamiliar_mode.is_empty()
	scope_mode=encounter_mode if encounter_mode.begins_with("unfamiliar-scope-") else ""
	scope_started=false
	scope_back=null
	scope_back_started=false
	scope_guard=false
	scope_forward_readback={}
	partner_active=encounter_mode.begins_with("partner")
	partner_need=float(scene[10]) if partner_active else 0.
	partner_urgency=float(scene[11]) if partner_active else 0.
	partner_window=float(scene[12]) if partner_active else 0.
	partner_fate=""
	partner_mark=0.
	partner_received_signal=false
	partner_body_signal_s=-1.
	encounter_sample={}
	replan_sent=-1.
	thought_wait_start=0
	replan_received=-1.
	revision={}
	revised_nod=0.
	revised_look=999.
	encounter_first_block=-1.
	encounter_block_z=0.
	ledger.epoch_ms=int(Time.get_unix_time_from_system()*1000.)-int(scene[1])*int(ledger.beat_ms)-(0 if uses_box else 1400)
	ledger["test_disable_cart_intent"]=not uses_box
	ledger["cart_pace"]=float(scene[5]) if uses_box and scene.size()>5 else 1.
	world_beat=-1
	cart_last_beat=-1
	processed_cart_beat=-2
	cart_seen=false
	cart_motion_seen=false
	if not follow:avatar.position=drill_start
	scope_start_z=avatar.position.z
	scope_peak_z=scope_start_z
	if uses_box:avatar.position.z=float(scene[4])
	objects[DETAIL_ITEM].z=clampf(float(scene[2]),.90,1.36)
	approach=Approach.new(self)
	withdrawal=Approach.new(self)
	pose_previous.clear()
	pose_origin.clear()
	pose_transition_key=""
	approach.jointed_arms=drill_jointed_arms
	approach.open_stride=drill_open_stride
	approach.torso_counter=drill_torso_counter
	reflex.clear()
	if view_only:info.text=drill_line()+"\n場面切替・Ghostが次に何をするか観察中"

func drill_line()->String:
	if drill_scenes.is_empty():return ""
	if coached_course:
		return "AKARI｜演出稽古 第%d景\n%s" % [step+1+int(ledger.get("coached_offset",0)),drill_live_scene]
	if coupled_rehearsal:
		return "AKARI｜同じ場面で三者が往復\n%s" % drill_live_scene
	if brain_learning:
		return "三者の学習稽古 ｜ 第%d回\n%s" % [step+1,drill_live_scene]
	if frozen_review:
		return "確認のみ・学習OFF ｜ 第%d回\n%s" % [step+1,drill_live_scene]
	if bool(ledger.get("continuous_training",false)):
		return "連続稽古 ｜ 学習ON ｜ 第%d回\n%s" % [step+1,drill_live_scene]
	if ledger.has("comparison_label"):
		var badge:=str(ledger.comparison_label).trim_prefix("Godot ｜ ")
		return badge+("\n学習ON：停止の減速を人の実演と比較" if badge.contains("手本で稽古") else "\n検証モード：学習データは更新しません")
	if drill_mixed:
		var skills:Dictionary=drill_stats.get("skills",{})
		return "AKARI ｜ 複数場面・学習ON\n接近 %d ｜ 見送り %d ｜ 回避 %d（各%d回）" % [int(skills.get("approach",0)),int(skills.get("cart_watch",0)),int(skills.get("cart_avoid",0)),drill_rounds]
	var state:=str(drill_stats.get("state",""))
	var result:="計測待ち"
	if state=="recorded":result="前の身体動作を計測・保存"
	elif state!="":result="前の回は学習対象外"
	return "AKARI ｜ NERVA 連続稽古・学習ON\n歩行を検証 %d／%d ｜ 今までの実測 %d件 ｜ 採用 %d\n%s" % [int(drill_stats.get("walking",0)),drill_rounds,int(drill_stats.get("count",0)),int(drill_stats.get("selected",0)),result]
var handoff_time:=1.
# Transition layer is after pose generation and before the result readback.
# Leg IK and protection remain authoritative; never blend planted feet.
const TRANSITION_BONES=["leftEye","rightEye","neck","head","spine","chest",
	"leftShoulder","rightShoulder","leftUpperArm","rightUpperArm",
	"leftLowerArm","rightLowerArm","leftHand","rightHand"]
var pose_transition_enabled:=true
var pose_origin:Dictionary={}
var pose_previous:Dictionary={}
var pose_transition_key:=""
var pose_elapsed:=0.
var seam_stats:Dictionary={}

func apply_pose_transition(dt:float,key:String)->void:
	var changed:=key!=pose_transition_key
	if changed:
		pose_transition_key=key
		pose_origin=pose_previous.duplicate()
		pose_elapsed=0.
	pose_elapsed+=dt
	for name in TRANSITION_BONES:
		if not indices.has(name):continue
		var idx:int=indices[name]
		var desired:Quaternion=rig.get_bone_pose_rotation(idx).normalized()
		var fast:bool=name.ends_with("Eye")
		var urgent:bool=key.begins_with("protect") or key.begins_with("withdraw")
		var duration:=.08 if fast else (.09 if urgent else (.18 if name in ["head","neck"] else .24)*handoff_time)
		var q:=desired
		if pose_transition_enabled and pose_origin.has(name) and pose_elapsed<duration:
			var factor:=smoothstep(0.,duration,pose_elapsed)
			var start:Quaternion=pose_origin[name]
			q=start.slerp(desired,factor).normalized()
		if pose_transition_enabled and pose_previous.has(name) and pose_elapsed<=duration+.10 and not urgent:
			var previous:Quaternion=pose_previous[name]
			var angular_limit:=deg_to_rad(125. if fast else (100. if name in ["neck","head"] else 80.))*dt
			var angular_step:=previous.angle_to(q)
			if angular_step>angular_limit and angular_step>.00001:
				q=previous.slerp(q,angular_limit/angular_step).normalized()
		if pose_transition_enabled:rig.set_bone_pose_rotation(idx,q)
		if pose_previous.has(name) and pose_elapsed<=duration+.035 and dt<=.022:
			var prev:Quaternion=pose_previous[name]
			var applied:=prev.angle_to(q)
			var proposed:=prev.angle_to(desired)
			var bucket:="eye" if fast else ("neck_head" if name in ["head","neck"] else "chest_arms")
			var metric:Dictionary=seam_stats.get(bucket,{"samples":0,"raw_deg":0.,"applied_deg":0.})
			metric.samples+=1
			metric.raw_deg=maxf(float(metric.raw_deg),rad_to_deg(proposed))
			metric.applied_deg=maxf(float(metric.applied_deg),rad_to_deg(applied))
			seam_stats[bucket]=metric
		pose_previous[name]=q

func last_staged_pose(name:String)->Quaternion:
	var idx:int=indices[name]
	return rig.get_bone_pose_rotation(idx)
func profile_file()->String:
	return dir.get_base_dir().path_join("motor-profile.json")
func load_profile()->void:
	var path:=profile_file()
	if not FileAccess.file_exists(path):return
	var record:Variant=JSON.parse_string(FileAccess.get_file_as_string(path))
	if record is Dictionary:
		motor.gain=clampf(float(record.get("gain",.84)),.65,1.25)
		motor.samples=maxi(0,int(record.get("samples",0)))
		motor.learning=bool(record.get("learning",true))
		pose_transition_enabled=bool(record.get("pose_transition",true))
		if approach and record.get("gait") is Dictionary:
			learned_gait=record.gait
			approach.speed_scale=clampf(float(learned_gait.get("speed",.38)),.33,.46)
			approach.stride_limit=clampf(float(learned_gait.get("stride",.19)),.16,.24)
			approach.step_period=clampf(float(learned_gait.get("period",.48)),.40,.56)
func save_profile()->void:
	if frozen_review:return
	var path:=profile_file()
	var f:=FileAccess.open(path+".tmp",FileAccess.WRITE)
	if not f:return
	var record:={"gain":motor.gain,"samples":motor.samples,"learning":motor.learning,"pose_transition":pose_transition_enabled}
	if not learned_gait.is_empty():record["gait"]=learned_gait
	f.store_string(JSON.stringify(record))
	f.close()
	DirAccess.rename_absolute(path+".tmp",path)

var step:=0
var phase:=0
var timer:=0.
var objects:Dictionary={}
var received:Dictionary={}
var rest_world:=Quaternion.IDENTITY
var completed_eye_pose:Dictionary={}
var peak_yaw:=0.
var peak_pitch:=0.
var first_yaw:=0.
var first_yaw_done:=false
var aim_eye:=0.
var aim_neck:=0.
var aim_head:=0.
var aim_torso:=0.
var body_clock:=0.
var rest_weight:=0.
var gesture_peak:=0.
var social_peak:=0.
var body_sample:Dictionary={}
const HandContact=preload("res://nerva/hand_contact.gd")
var hand_contact_samples:Dictionary={}
const FingerTargets=preload("res://nerva/observed_finger_targets.gd")
const FingerPads=preload("res://nerva/finger_contact_pads.gd")
const ObjectContact=preload("res://nerva/object_contact_sensor.gd")
const RoomManipulable=preload("res://nerva/room_manipulable.gd")
var physical_room_props:Dictionary={}
var physical_room_bounds:Array[AABB]=[]
var hand_watch:Dictionary={}
const EYE_QUERY_LAYER:=131072
var eye_surfaces:Dictionary={}
var eye_recent:Dictionary={}
var eye_current:Dictionary={}
var local_finger_pads:Dictionary={}
const WholeSupport=preload("res://nerva/whole_support.gd")
var whole:RefCounted
var whole_sample:Dictionary={}
var joint_sense_result:Dictionary={}
var endpoint_result:Dictionary={}
var step_floor_zero:Dictionary={}
var step_trace:Array=[]
var step_trace_next:=0.
var step_frame:=Basis.IDENTITY
var step_origin:=Vector3.ZERO
var step_guard_reason:=""
var step_trace_ready:=false
const SupportStep=preload("res://nerva/support_step.gd")
var directed_step:RefCounted
var step_recent_floor:Dictionary={}
const SpeakerApproach=preload("res://nerva/speaker_approach.gd")
var room_people:Dictionary={}
var speaker_goal:RefCounted
var last_visible_view:Array=[]
var trial_count:=5
var world_layout:=""
var view_only:=false
var capture_review:=false
var captured:=0
var object_markers:Dictionary={}
var custom_world:Dictionary={}
var features:Dictionary={}
var ledger:Dictionary={}
var world_beat:int=-1
var open_room:="workroom"
var open_layout:=false
var autonomous_layout:=false
const ROOM_PROP:="room-moving-shape"
var room_prop:MeshInstance3D
var restored_room:Node3D
var restored_seen:Dictionary={}
var use_original_room:=false
var room_static_contents:Array=["paper","lamp",DETAIL_ITEM,"item_a","item_b"]
var room_seconds:=0.
var room_first_move:=10.
var room_crossing:=3.
var room_center_hold:=2.2
var room_prop_z:=.73
var room_prop_velocity:=0.
var room_prop_contact_observed:=false
var room_prop_blocked_at:=-1.
var room_prop_settled_at:=-1.
var room_prop_observed:Dictionary={}
const ROOM_PROP_EXTENT:=Vector3(.34,.30,.26)

func make_room_prop()->void:
	room_prop=MeshInstance3D.new()
	var mesh:=BoxMesh.new()
	mesh.size=ROOM_PROP_EXTENT
	var mat:=StandardMaterial3D.new()
	mat.albedo_color=Color("#90785a")
	mesh.material=mat
	room_prop.mesh=mesh
	room_prop.position=Vector3(-1.78,.15,room_prop_z)
	room_prop.hide()
	add_child(room_prop)
	objects[ROOM_PROP]=room_prop.position
	object_markers[ROOM_PROP]=room_prop

func advance_room_prop(dt:float)->void:
	if not room_prop:return
	room_seconds+=dt
	var elapsed:=room_seconds-room_first_move
	var t:=fposmod(maxf(elapsed,0.),24.)
	var half:=room_crossing*.5
	var x:=-1.78
	if t<half:
		x=lerpf(-1.78,0.,t/half)
	elif t<half+room_center_hold:
		x=0.
	else:
		x=lerpf(0.,1.78,clampf((t-half-room_center_hold)/half,0.,1.))
	# The far side of the room is outside this observation window; no teleport
	# across the visible lane when the visit ends.
	var show_now:=elapsed>=0. and t<room_crossing+room_center_hold
	room_prop_velocity=(x-room_prop.position.x)/maxf(dt,.001) if show_now and room_prop.visible else 0.
	room_prop.position.x=x
	room_prop.visible=show_now
	objects[ROOM_PROP]=room_prop.position

func room_prop_visual()->Dictionary:
	if not room_prop or not room_prop.visible:return {}
	var v:=room_prop.position-avatar.position
	var distance:=Vector2(v.x,v.z).length()
	if distance<.035 or distance>2.5 or absf(wrapf(atan2(v.x,v.z)-avatar.rotation.y,-PI,PI))>1.12:return {}
	return {"id":ROOM_PROP,"kind":"item","visibility":"visible","distance":snappedf(distance,.01),
		"brightness":.53,"relative_m":[snappedf(v.x,.01),snappedf(v.y,.01),snappedf(v.z,.01)],
		"bearing_rad":atan2(v.x,v.z),"meaning_unknown":true,
		"observed_lateral_speed_m_s":snappedf(room_prop_velocity,.01),
		"optics":{"shape":"rectangular","extent_cm":[34,30,26],"color":"90785a"}}

func room_prop_blocks_path(predict:=false)->bool:
	if not room_prop or not room_prop.visible:return false
	var near_z:=room_prop.position.z-ROOM_PROP_EXTENT.z*.5-.17
	var far_z:=room_prop.position.z+ROOM_PROP_EXTENT.z*.5+.17
	var body_z:=avatar.position.z
	var going_to:=float(objects[DETAIL_ITEM].z)-.45
	if far_z<body_z or near_z>going_to:return false
	var radius:=ROOM_PROP_EXTENT.x*.5+.25
	var side:=room_prop.position.x-avatar.position.x
	var next:=side+(room_prop_velocity*.30 if predict else 0.)
	return minf(side,next)<=radius and maxf(side,next)>=-radius

func room_prop_contacts_body()->bool:
	if not room_prop or not room_prop.visible:return false
	var v:=room_prop.position-avatar.position
	return absf(v.x)<ROOM_PROP_EXTENT.x*.5+.13 and absf(v.z)<ROOM_PROP_EXTENT.z*.5+.09

func load_room_people(config:Variant)->void:
	if not config is Array:return
	for raw in config.slice(0,6):
		if not raw is Dictionary or not raw.get("id") is String:continue
		var key:String=raw.id
		if not key.begins_with("person-") or key.length()>40 or objects.has(key):continue
		var pos:Variant=raw.get("xz")
		if not pos is Array or pos.size()!=2:continue
		if not (pos[0] is float or pos[0] is int) or not (pos[1] is float or pos[1] is int):continue
		if not is_finite(float(pos[0])) or not is_finite(float(pos[1])) or absf(float(pos[0]))>2. or absf(float(pos[1]))>3.:continue
		objects[key]=Vector3(float(pos[0]),.82,float(pos[1]))
		room_static_contents.append(key)
		room_people[key]={"text_speaker":raw.get("text_speaker")==true,"until_s":clampf(float(raw.until_s),.2,60.) if raw.has("until_s") else INF}

func observed_speaker(id:String)->Dictionary:
	if not room_people.has(id) or not room_people[id].text_speaker or not object_is_visible(id):return {}
	return {"id":id,"position":objects[id]}

func step_space_is_observed_clear(at:Vector3)->bool:
	# Actual collision probes within the current room. Do not treat unknown
	# floor or collisions as free just because a motor objective exists.
	if not autonomous_layout or whole==null:return false
	if whole.floor_below(at).is_empty():
		# Root centre can be on a seam between exact floorboard meshes while
		# both real supporting feet are over the same level. Require measured
		# surfaces on BOTH sides; a hole or floor edge remains unavailable.
		var offset:=avatar.global_basis.orthonormalized().x*.060
		var left_hit:Dictionary=whole.floor_below(at-offset)
		var right_hit:Dictionary=whole.floor_below(at+offset)
		if left_hit.is_empty() or right_hit.is_empty():return false
		if absf(float(left_hit.position.y)-float(right_hit.position.y))>.008:return false
		if absf(at.y-float(left_hit.position.y))>.055 or absf(at.y-float(right_hit.position.y))>.055:return false
	if restored_room and not restored_room.clear_body_shift(avatar.global_position,at):return false
	var xz:=Vector2(at.x,at.z)
	if room_prop and room_prop.visible:
		var box:=Rect2(Vector2(room_prop.position.x,room_prop.position.z)-
			Vector2(ROOM_PROP_EXTENT.x,ROOM_PROP_EXTENT.z)*.5,
			Vector2(ROOM_PROP_EXTENT.x,ROOM_PROP_EXTENT.z)).grow(.20)
		if box.has_point(xz):return false
	for key in objects:
		if key==ROOM_PROP:continue
		if room_people.has(key) and room_seconds>=float(room_people[key].until_s):continue
		if key==CART:
			if new_cart_notice():return false
			continue
		if not key in room_static_contents and not (key=="visitor" and object_is_visible("visitor")):continue
		var pos:Vector3=objects[key]
		if xz.distance_to(Vector2(pos.x,pos.z))<(.43 if key=="visitor" or room_people.has(key) else .24):return false
	return true

func step_foot_space_is_observed_clear(a:Vector3,b:Vector3,toe_offset:Vector3)->bool:
	if not restored_room or whole==null or whole.floor_below(a).is_empty() or whole.floor_below(b).is_empty():return false
	if room_prop and room_prop.visible:
		# Do not bypass a dynamic prop or the existing protection path.
		return step_space_is_observed_clear(b)
	if new_cart_notice():return false
	return restored_room.clear_foot_shift(a,b,toe_offset)

var os_rehearsal:=false
const FreeMotor=preload("res://nerva/free_motor.gd")
var os_free:=false
var free_motor:RefCounted
var free_scene:=-1
var free_next_scene:=0
var free_scene_ms:=0
var free_visitor_home:=Vector3.ZERO
var free_visitor_visible:=false
var free_visitor_velocity:=Vector3.ZERO
var free_lit:=false
var free_signal_material:StandardMaterial3D
var free_signal_light:OmniLight3D
var free_pause_until:=0
var free_wall:MeshInstance3D
var free_bounds:=Rect2()
var free_start_range:=0.
var free_latest:Dictionary={}
var free_critique:Button
func free_clearance(start:Vector3, between:Vector3, extent:float)->float:
	var radius:=.23
	for i in range(1,1+int(ceil(extent/.012))):
		var d:=minf(extent,.012*i)
		var at:=start+between*d
		var xz:=Vector2(at.x,at.z)
		var person:Vector3=objects["visitor"]
		var near_person:=free_visitor_visible and xz.distance_to(Vector2(person.x,person.z))<.47
		if near_person or free_bounds.grow(radius).has_point(xz) or absf(at.x)>1.45 or at.z<-.18 or at.z>2.9:
			return maxf(0.,d-.022)
	return extent

func free_layout()->void:
	var n:=free_next_scene
	if n==free_scene:return
	free_scene=n
	free_scene_ms=Time.get_ticks_msec()
	avatar.position=Vector3.ZERO
	avatar.rotation.y=0.
	var variant:=n%3
	var offset:float=[0.,.50,-.42,.78,-.73][n%5]
	var width:float=[.54,.68,.62,.40][n%4]
	var depth:float=[.64,.87,.49][int(n/3.)%3]
	free_bounds=Rect2(offset-width*.5,depth,width,.33)
	free_wall.position=Vector3(offset,.51,depth+.16)
	(free_wall.mesh as BoxMesh).size=Vector3(width,1.02,.33)
	objects["障害物"]=Vector3(offset,.55,depth+.16)
	objects[DETAIL_ITEM]=Vector3([0.,-.55,.62,.82,-.81][(n+int(n/3.))%5],1.18,1.95)
	free_visitor_home=Vector3([.10,-.48,.63,-.93,.94][(n+int(n/4.))%5],1.15,[2.27,2.52,1.83][variant])
	for key in [DETAIL_ITEM,"visitor","障害物"]:
		if object_markers.has(key):object_markers[key].position=objects[key]
	open_room=["作業室","搬入口","通路"][variant]
	tick_free_environment()

func tick_free_environment() -> void:
	if free_scene<0:return
	# These are changes in the room on its own clock, not rewards for waiting
	# or signals about what AKARI should do.
	var age:=float(Time.get_ticks_msec()-free_scene_ms)/1000.
	var variant:=free_scene%3
	var side:=1. if free_scene%2==0 else -1.
	var enter_at:float=[2.5,5.0,3.5][variant]
	var enter_time:float=[4.5,3.6,4.2][variant]
	var leave_at:float=[12.0,15.0,9.0][variant]
	var outside:=Vector3(side*1.72,1.15,free_visitor_home.z)
	var exit:=Vector3(-side*1.72,1.15,free_visitor_home.z)
	var u:=clampf((age-enter_at)/enter_time,0.,1.)
	var v:=clampf((age-leave_at)/4.5,0.,1.)
	free_visitor_visible=age>=enter_at and age<leave_at+4.5
	objects["visitor"]=outside.lerp(free_visitor_home,u) if v<=0. else free_visitor_home.lerp(exit,v)
	free_visitor_velocity=(free_visitor_home-outside)/enter_time if u>0. and u<1. else (
		(exit-free_visitor_home)/4.5 if v>0. and v<1. else Vector3.ZERO)
	if object_markers.has("visitor"):
		object_markers["visitor"].visible=free_visitor_visible
		object_markers["visitor"].position=objects["visitor"]+Vector3(0.,-.32,0.)
	var light_at:float=[6.,2.,11.][variant]
	free_lit=age>=light_at and age<light_at+7.
	if free_signal_material:
		free_signal_material.emission_enabled=free_lit
		free_signal_material.albedo_color=Color("#f8cf6b") if free_lit else Color("#796242")
	if free_signal_light:free_signal_light.visible=free_lit

func update_free_critique() -> void:
	if not os_free or not is_instance_valid(free_critique):return
	var ident:=str(free_latest.get("id",""))
	var reply:Variant=read("critique_ack")
	var saved:bool=not ident.is_empty() and reply is Dictionary and reply.get("id")==ident
	free_critique.disabled=link_down or ident.is_empty() or saved
	free_critique.text="おかしい（記録済み）" if saved else "おかしい"
	free_critique.tooltip_text="最後に実測した移動にダメ出し。次の動きは指定しません。" if not ident.is_empty() else "ダメ出しできる移動がまだありません。"
var os_rehearsal_last:Dictionary={}
var open_quiet:=false
var open_approach:=false
var character_talk_text:RichTextLabel
var character_talk_id:=""
var character_talk_frame:=-1

func begin_character_talk(packet:Dictionary) -> void:
	character_talk_id=""
	if packet.get("mode","")!="text" or not body_on:
		return
	var line:=str(packet.get("text",""))
	var ident:=str(packet.get("id",""))
	if line.strip_edges().is_empty() or line.length()>16000 or ident.is_empty():
		return
	if character_talk_text==null:
		var layer:=CanvasLayer.new()
		layer.layer=8
		add_child(layer)
		var frame:=PanelContainer.new()
		layer.add_child(frame)
		frame.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_WIDE)
		frame.offset_left=22.
		frame.offset_right=-22.
		frame.offset_bottom=-20.
		frame.offset_top=-165.
		var style:=StyleBoxFlat.new()
		style.bg_color=Color("#151c2a")
		style.content_margin_left=15.
		style.content_margin_right=15.
		style.content_margin_top=11.
		style.content_margin_bottom=10.
		frame.add_theme_stylebox_override("panel",style)
		character_talk_text=RichTextLabel.new()
		character_talk_text.bbcode_enabled=false
		character_talk_text.scroll_active=true
		character_talk_text.add_theme_font_size_override("normal_font_size",19)
		frame.add_child(character_talk_text)
		if view_only:
			get_window().title="AKARI OS"
	character_talk_text.text=line
	character_talk_text.scroll_to_line(0)
	character_talk_id=ident
	character_talk_frame=Engine.get_process_frames()

func character_talk_result() -> Dictionary:
	if character_talk_id.is_empty() or character_talk_text==null:
		return {}
	return {"id":character_talk_id,"text_sha256":character_talk_text.text.sha256_text(),
		"visible":character_talk_text.is_visible_in_tree() and body_on
		and Engine.get_process_frames()>character_talk_frame}

func _ready() -> void:
	var args:=OS.get_cmdline_user_args()
	if not args.size() in [3,4,5] or not load_body() or not load_constraints():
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
	motor=Motor.new(self)
	practice_meter=PracticeReadback.new(self)
	voice=SpeechActor.new()
	add_child(voice)
	voice.setup(motor,dir)
	mouth_review=FileAccess.file_exists(dir.path_join("mouth-review"))
	practice_demo=FileAccess.file_exists(dir.path_join("practice-demo"))
	feet_demo=FileAccess.file_exists(dir.path_join("feet-demo"))
	var drill_path:=dir.path_join("practice-scenes.json")
	if FileAccess.file_exists(drill_path):
		var drill:Variant=JSON.parse_string(FileAccess.get_file_as_string(drill_path))
		if drill is Dictionary and drill.get("scenes") is Array:
			drill_scenes=drill.scenes
			drill_rounds=int(drill.rounds)
			drill_jointed_arms=bool(drill.get("jointed_arms",false))
			drill_open_stride=bool(drill.get("open_stride",false))
			drill_torso_counter=bool(drill.get("torso_counter",false))
			drill_mixed=bool(drill.get("mixed",false))
			timely_replan=bool(drill.get("replan",false))
			look_at_feet=bool(drill.get("feet_view",false))
	drill_start=avatar.position
	if args.size()==5 and args[4]=="embodied":
		approach=Approach.new(self)
		withdrawal=Approach.new(self)
		objects[DETAIL_ITEM]=Vector3(0.,1.10,1.20)
		objects[CART]=Vector3(-.72,.28,.68)
	hip_origin_x=p("hips").x
	load_profile()
	if FileAccess.file_exists(dir.path_join("freeze-motor")):
		frozen_review=true
		motor.learning=false
	rest_world=rig.get_bone_global_pose(indices["head"]).basis.get_rotation_quaternion()
	var left:=Vector3(-.9,1.2,1.3)
	var right:=Vector3(.8,1.2,1.4)
	if world_layout=="independent-variation":
		left.x*=1.22
		right.z*=1.20
	objects.merge({"paper":left,"lamp":right})
	if world_layout=="social" or world_layout.begins_with("living"):
		objects["visitor"]=Vector3(.22,1.2,1.12)
	if world_layout.begins_with("living"):
		objects["unlabeled_card"]=Vector3(.55,1.38,1.4)
		objects["unlabeled_switch"]=Vector3(-.64,1.26,1.48)
	if world_layout.begins_with("custom"):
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
	open_layout=world_layout.begins_with("living-open")
	autonomous_layout=world_layout.begins_with("living-open-autonomous")
	if autonomous_layout:
		whole=WholeSupport.new(self)
		use_original_room=FileAccess.file_exists(dir.path_join("restore-room"))
		if not use_original_room:whole.add_level_floor()
	if autonomous_layout:
		objects["item_a"]=Vector3(-.54,1.16,1.25)
		objects["item_b"]=Vector3(.53,1.21,1.39)
	os_free=world_layout.begins_with("living-open-os-free")
	os_rehearsal=os_free or world_layout.begins_with("living-open-os-rehearsal")
	if os_free:
		objects["障害物"]=Vector3.ZERO
		features["障害物"]={"kind":"obstacle","brightness":.22,"visible_form":"crate"}
		free_motor=FreeMotor.new(self)
		free_wall=MeshInstance3D.new()
		free_wall.mesh=BoxMesh.new()
		var blocker:=StandardMaterial3D.new()
		blocker.albedo_color=Color("#8d6748")
		free_wall.material_override=blocker
		add_child(free_wall)
	if open_layout:
		var data:Variant=JSON.parse_string(FileAccess.get_file_as_string(args[3]))
		if not data is Dictionary or not data.has("epoch_ms") or not data.has("seed"):
			get_tree().quit(8)
			return
		ledger=data
		if autonomous_layout:
			# Geometry and timing, not an instruction to the actor. Optional
			# settings also let the same regular room be tested reproducibly.
			var ambient:Dictionary=ledger.get("room_motion",{}) if ledger.get("room_motion") is Dictionary else {}
			room_first_move=clampf(float(ambient.get("first_move_s",8.+int(ledger.seed)%4)),0.,60.)
			room_crossing=clampf(float(ambient.get("crossing_s",3.)),.70,8.)
			room_center_hold=clampf(float(ambient.get("center_hold_s",2.2)),.15,10.)
			room_prop_z=clampf(float(ambient.get("depth_m",.73)),.46,1.20)
			var requested:Variant=ambient.get("static_items")
			if requested is Array:
				room_static_contents=room_static_contents.filter(func(x):return x in requested)
			if not use_original_room:
				make_room_prop()
				load_room_people(ledger.get("room_people",[]))
		frozen_review=frozen_review or bool(ledger.get("frozen_review",false))
		thought_trial=bool(ledger.get("thought_experiment",false))
		brain_learning=bool(ledger.get("brain_learning",false))
		coupled_rehearsal=bool(ledger.get("coupled_rehearsal",false))
		coached_course=bool(ledger.get("coached_course",false))
		if frozen_review:motor.learning=false
		if approach:
			avatar.position.z=clampf(float(ledger.get("test_spawn_z",0.)),0.,.62)
			if ledger.has("test_fixture_z"):
				objects[DETAIL_ITEM].z=clampf(float(ledger.test_fixture_z),.90,1.36)
			approach.toe_hinge_enabled=not bool(ledger.get("test_disable_toe_hinge",false))
			approach.landing_blend=not bool(ledger.get("test_legacy_landing",false))
			approach.jointed_arms=bool(ledger.get("jointed_arms",false))
			approach.open_stride=bool(ledger.get("open_stride",false))
			approach.torso_counter=bool(ledger.get("torso_counter",false))
		objects["passing_fixture"]=Vector3(0.,.14,.26)
	if world_layout in ["living-visible","living-review","living-open-visible","living-open-review","custom-review","living-open-autonomous-visible","living-open-os-rehearsal-visible","living-open-os-free-visible"]:
		view_only=true
		capture_review=world_layout.ends_with("-review")
		add_live_view()
		if not mouth_review and FileAccess.file_exists(dir.path_join("heart-hud")):
			heart_gate=FileAccess.file_exists(dir.path_join("heart-gate"))
			heart_hud=HeartHUD.new()
			var hud_layer:=CanvasLayer.new()
			hud_layer.layer=3
			add_child(hud_layer)
			hud_layer.add_child(heart_hud)
			info.custom_minimum_size.x=280
			info.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
		if drill_scenes.any(func(x):return x.size()>7 and str(x[7]).begins_with("unfamiliar-")):
			unfamiliar_prop=MeshInstance3D.new()
			var volume:=BoxMesh.new()
			volume.size=Vector3(.92,.15,.10)
			unfamiliar_lamp=StandardMaterial3D.new()
			unfamiliar_lamp.emission_enabled=true
			volume.material=unfamiliar_lamp
			unfamiliar_prop.mesh=volume
			unfamiliar_prop.position=Vector3(0.,.47,.91)
			add_child(unfamiliar_prop)
		if drill_scenes.any(func(x):return x.size()>12):
			var rack:=MeshInstance3D.new()
			var cube:=BoxMesh.new()
			cube.size=Vector3(.47,.96,.33)
			var material:=StandardMaterial3D.new()
			material.albedo_color=Color("#759481")
			cube.material=material
			rack.mesh=cube
			rack.position=Vector3(.96,.48,1.76)
			add_child(rack)
		if approach:
			for child in get_children():
				if child is Camera3D:
					child.position=Vector3(-2.95,1.30,3.20)
					child.look_at(Vector3(0.,.85,.52))
					child.fov=35.
		get_window().title="AKARI OS ｜ 学習稽古場" if os_rehearsal else ("AKARI OS ｜ ローカル" if autonomous_layout else "AKARI ｜ NERVA ローカル稽古場")
		var key_light:DirectionalLight3D
		for stage_part in get_children():
			if stage_part is DirectionalLight3D:
				key_light=stage_part
				key_light.shadow_enabled=true
				key_light.directional_shadow_max_distance=8.0
				key_light.shadow_blur=1.7
				break
		var col:VBoxContainer=info.get_parent()
		for child in col.get_children():
			if child!=info and (not child is Button or child.text!="正面／斜め"):
				child.queue_free()
		add_button(col,"Ghost 接続 ON／OFF",func():
			ghost_switch=not ghost_switch
			if not ghost_switch and socket:socket.close()
		)
		if os_free:
			free_critique=Button.new()
			free_critique.text="おかしい"
			free_critique.disabled=true
			free_critique.pressed.connect(func():
				if free_latest.is_empty():return
				write("critique",{"id":free_latest.id,"step":free_latest.step,"text":"おかしい"})
)
			col.add_child(free_critique)
		if practice_demo:
			get_window().title="Godot ｜ AKARI つま先の実地試験" if feet_demo else "Godot ｜ AKARIの稽古後・初見の通路"
			if feet_demo:
				look_at_feet=true
				switch_foot_view()
				add_button(col,"足元／全身",func():
					look_at_feet=not look_at_feet
					switch_foot_view())
			demo_button=Button.new()
			demo_button.text="実演を始める"
			demo_button.pressed.connect(func():
				ledger.epoch_ms=int(Time.get_unix_time_from_system()*1000.)-int(ledger.get("demo_beat",9))*int(ledger.beat_ms)-1500
				demo_ready=true
				demo_button.disabled=true
				info.text="現場を観察中…")
			col.add_child(demo_button)
			var close_button:=Button.new()
			close_button.text="試験を閉じる"
			close_button.pressed.connect(func():get_tree().quit())
			col.add_child(close_button)
		if not drill_scenes.is_empty():
			get_window().title="Godot ｜ AKARI 歩幅と腕振り・学習ON" if drill_open_stride else ("Godot ｜ AKARI 腕の分節・学習ON" if drill_jointed_arms else "Godot ｜ AKARI 連続稽古・学習ON")
			switch_foot_view()
			if drill_torso_counter:get_window().title="Godot ｜ AKARI 骨盤と肩・学習ON"
			if drill_mixed:get_window().title="Godot ｜ AKARI 複数場面・学習ON"
			if drill_scenes.any(func(x):return x.size()>7):get_window().title="Godot ｜ AKARI 進路が変わる稽古"
			if coupled_rehearsal:get_window().title="Godot ｜ AKARI 三者の往復稽古"
			if coached_course:get_window().title="Godot ｜ AKARI ダメ出しと再確認の稽古"
			if ledger.has("comparison_label"):get_window().title=str(ledger.comparison_label)
			if bool(ledger.get("continuous_training",false)):
				get_window().title="Godot ｜ AKARI 連続稽古・学習ON" if not drill_scenes.any(func(x):return x.size()>7) else ("Godot ｜ AKARI 途中で判断する稽古" if timely_replan else "Godot ｜ AKARI 進路が変わる稽古")
				if drill_scenes.any(func(x):return x.size()>12):get_window().title="Godot ｜ AKARI 選択の結果を経験する稽古"
				if drill_scenes.any(func(x):return x.size()>7 and str(x[7]).begins_with("unfamiliar-")):
					get_window().title="Godot ｜ AKARI 初見の搬入区画"
				if drill_scenes.any(func(x):return x.size()>7 and str(x[7]).begins_with("unfamiliar-scope-")):
					get_window().title="Godot ｜ AKARI 観察・対人・立て直しの稽古"
				if thought_trial:get_window().title=("Godot ｜ AKARI ダメ出しと再確認の稽古" if coached_course else ("Godot ｜ AKARI 三者の学習稽古" if brain_learning else "Godot ｜ AKARI Brain・Ghost・NERVA 思考実験"))
				drill_coach_label=Label.new()
				drill_coach_label.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
				drill_coach_label.text="ダメ出し（実測ベース）：最初の動きを観察中"
				drill_coach_label.add_theme_color_override("font_color",Color("#ffdc9e"))
				col.add_child(drill_coach_label)
				col.move_child(drill_coach_label,1)
			if heart_hud:get_window().title="Godot ｜ AKARI 心の調光盤・稽古場"
			var camera_button:=Button.new()
			camera_button.text="足元／全身"
			camera_button.pressed.connect(func():
				look_at_feet=not look_at_feet
				switch_foot_view())
			col.add_child(camera_button)
			var finish_button:=Button.new()
			finish_button.text="今回の稽古を終了"
			finish_button.pressed.connect(func():get_tree().quit())
			col.add_child(finish_button)
		add_button(col,"NERVA ON／OFF",func(): motor_on=not motor_on)
		add_button(col,"発話を止める",func():voice.end("interrupted"))
		if mouth_review:
			col.get_parent().hide()
			for child in get_children():
				if child is Camera3D:
					var head_pos:=rig.to_global(p("head"))
					child.position=head_pos+Vector3(0.,0.,.86)
					child.look_at(head_pos+Vector3(0.,.02,0.))
					child.fov=32.
		add_button(col,"仮義体 ON／OFF",func():
			body_on=not body_on
			avatar.visible=body_on
		)
		add_button(col,"NERVAの学習を固定／再開",func():
			if frozen_review:return
			if not frozen_review:
				motor.learning=not motor.learning
				save_profile()
		)
	for key in objects:
		if key==ROOM_PROP:continue
		if not view_only and (not autonomous_layout or key not in ["item_a","item_b"]):continue
		var marker:=MeshInstance3D.new()
		var ball:=SphereMesh.new()
		ball.radius=.06
		ball.height=.12
		marker.mesh=ball
		if key==DETAIL_ITEM or key==CART:
			var face:=BoxMesh.new()
			face.size=Vector3(.20,.12,.095) if key==DETAIL_ITEM else Vector3(.36,.48,.29)
			var yellow:=StandardMaterial3D.new()
			yellow.albedo_color=Color("#ecc06f") if key==DETAIL_ITEM else Color("#839cab")
			face.material=yellow
			marker.mesh=face
			if os_free and key==DETAIL_ITEM:
				free_signal_material=yellow
				yellow.emission=Color("#ffd467")
				free_signal_light=OmniLight3D.new()
				free_signal_light.light_color=Color("#ffd467")
				free_signal_light.light_energy=.58
				free_signal_light.omni_range=.70
				free_signal_light.position=Vector3(0.,-.08,-.12)
				marker.add_child(free_signal_light)
		if autonomous_layout and key in ["item_a","item_b"]:
			var prop:=BoxMesh.new()
			prop.size=Vector3(.20,.11,.08) if key=="item_a" else Vector3(.12,.24,.12)
			var finish_material:=StandardMaterial3D.new()
			finish_material.albedo_color=Color("#898a95") if key=="item_a" else Color("#677863")
			prop.material=finish_material
			marker.mesh=prop
		if room_people.has(key) or (key=="visitor" and (os_free or drill_scenes.any(func(x):return x.size()>7))):
			var figure:=CapsuleMesh.new()
			figure.radius=.15
			figure.height=1.64
			var blue:=StandardMaterial3D.new()
			blue.albedo_color=Color("#769cc8")
			figure.material=blue
			marker.mesh=figure
		marker.position=objects[key]
		add_child(marker)
		object_markers[key]=marker
	if use_original_room:
		var adapter:=load("res://nerva/room_restore.gd") as Script
		if adapter==null:
			get_tree().quit(8)
			return
		if view_only:
			for child in get_children():
				if child is WorldEnvironment or child is DirectionalLight3D or child is MeshInstance3D:
					remove_child(child)
					child.queue_free()
		restored_room=adapter.new()
		add_child(restored_room)
		if not restored_room.restore(avatar) or not restored_room.attach_floor_surfaces():
			push_error("Could not restore the original room and floor; no substitute room.")
			get_tree().quit(8)
			return
		objects.clear()
		room_static_contents.clear()
		whole.clearance=restored_room.clear_body_shift
		if view_only:
			for child in get_children():
				if child is Camera3D:
					child.position=Vector3(-1.20,1.34,-.60)
					child.look_at(Vector3(.02,.91,-2.58),Vector3.UP)
					child.fov=47.
					child.far=200.
			get_window().title="AKARI OS ｜ 元の部屋"
	if autonomous_layout:setup_eye_surfaces()

## Observation colliders match rendered props and have no motor collision
## layer or mask. They cannot push a prop, support the body, or attest contact.
func setup_eye_surfaces()->void:
	for key in object_markers:
		setup_single_eye_surface(str(key))
	for side in ["left","right"]:
		# Normal presentation is landmark-only until a motor action safely
		# sets up physical contact; placing a prop must not enable the pads.
		var pads:=FingerPads.new(self,side,262144)
		add_child(pads)
		pads.set_physics_process(false)
		local_finger_pads[side]=pads

func setup_single_eye_surface(key:String)->void:
	if eye_surfaces.has(key):return
	var marker:MeshInstance3D=object_markers.get(key)
	if not is_instance_valid(marker):return
	var shape:Shape3D
	if marker.mesh is BoxMesh:
		shape=BoxShape3D.new()
		shape.size=marker.mesh.size
	elif marker.mesh is SphereMesh:
		shape=SphereShape3D.new()
		shape.radius=marker.mesh.radius
	elif marker.mesh is CapsuleMesh:
		shape=CapsuleShape3D.new()
		shape.radius=marker.mesh.radius
		shape.height=marker.mesh.height
	else:return
	var surface:=StaticBody3D.new()
	surface.collision_layer=EYE_QUERY_LAYER
	surface.collision_mask=0
	var hit:=CollisionShape3D.new()
	hit.shape=shape
	surface.add_child(hit)
	marker.add_child(surface)
	eye_surfaces[key]=surface

## Attach only scene-authored objects. This never reinterprets a visual marker,
## activates the fingers, or supplies an action to the model.
func register_room_prop(fixture:MeshInstance3D,key:String,size:Vector3,mass:float,offset:=Vector2.ZERO)->bool:
	if not autonomous_layout or objects.has(key) or object_markers.has(key):return false
	var item:=RoomManipulable.place_on(self,fixture,key,size,mass,offset)
	if item.is_empty():return false
	object_markers[key]=item.marker
	objects[key]=item.marker.global_position
	features[key]={"kind":"item","brightness":.57,"visible_form":"rectangular"}
	room_static_contents.append(key)
	physical_room_props[key]=item.prop
	physical_room_bounds.append(item.bounds)
	setup_single_eye_surface(key)
	return true

func track_room_props()->void:
	for key in physical_room_props.keys():
		var prop:Variant=physical_room_props[key]
		if is_instance_valid(prop):
			objects[key]=prop.global_position
		else:
			physical_room_props.erase(key)
			objects.erase(key)
			features.erase(key)
			object_markers.erase(key)
			eye_surfaces.erase(key)
			eye_recent.erase(key)
			eye_current.erase(key)
			room_static_contents.erase(key)

func sees_physical_prop(key:String)->bool:
	var prop:Variant=physical_room_props.get(key)
	var mark:Variant=object_markers.get(key)
	if not is_instance_valid(prop) or not is_instance_valid(mark) or not mark.is_visible_in_tree():return false
	for eye in ["leftEye","rightEye"]:
		if not indices.has(eye):continue
		var origin:=rig.to_global(p(eye))
		var target:Vector3=prop.global_position
		if origin.distance_to(target)>3.2:continue
		var mask:=RoomManipulable.SUPPORT_LAYER|RoomManipulable.PROP_LAYER|EYE_QUERY_LAYER
		var ray:=PhysicsRayQueryParameters3D.create(origin,target,mask)
		var hit:=get_world_3d().direct_space_state.intersect_ray(ray)
		if hit.get("rid")==prop.get_rid():return true
		var surface:StaticBody3D=eye_surfaces.get(key)
		if is_instance_valid(surface) and hit.get("rid")==surface.get_rid():return true
	return false

func hand_guard_geometry()->Array:
	var result:=object_markers.values()
	result.append_array(physical_room_bounds)
	return result

## A scene may supply a physical prop with the observed mesh underneath it
## and live fingerprint pads. Visual-only markers never become physical props.
## This observer never enables pads or adds constraints/forces to either body.
func update_physical_hand_watch()->void:
	var goal:Dictionary=received.get("endpoint_effect",{})
	var key:=str(received.get("object",""))
	var action:=str(received.get("id",""))
	var side:="left" if goal.get("part")=="leftHand" else ("right" if goal.get("part")=="rightHand" else "")
	var marker:MeshInstance3D=object_markers.get(key)
	var source:ObjectContact=marker.get_parent() as ObjectContact if is_instance_valid(marker) else null
	var pads:FingerPads=local_finger_pads.get(side)
	if (phase!=2 or link_down or not motor_on or not body_on or received.get("intent")!="body_effect"
			or goal.get("relation") not in ["near_surface","near_opposing_surfaces"]
			or not is_instance_valid(source) or source.get_meta("observed_id","")!=key
			or not is_instance_valid(pads) or not pads.is_physics_processing() or not pads.ready_sample
			or not marker.is_visible_in_tree() or not object_is_visible(key,true)):
		clear_physical_hand_watch()
		return
	if (hand_watch.get("source")==source and hand_watch.get("action")==action
			and hand_watch.get("key")==key and hand_watch.get("step")==step):return
	clear_physical_hand_watch()
	if source.watch(action,key,side,pads.thumb,pads.index):
		hand_watch={"source":source,"action":action,"key":key,"step":step}

func clear_physical_hand_watch()->void:
	var source:ObjectContact=hand_watch.get("source")
	if is_instance_valid(source):source.clear_watch()
	hand_watch.clear()

func physical_hand_sample()->Dictionary:
	if link_down or not motor_on or not body_on or endpoint_result.get("state") in ["guarded","target_lost"]:
		return {}
	var source:ObjectContact=hand_watch.get("source")
	if not is_instance_valid(source) or hand_watch.get("step")!=step:return {}
	var sample:=source.receipt(hand_watch.action,hand_watch.key)
	if not sample.is_empty():sample["step"]=step
	return sample

func scan_finger_target(key:String)->Array:
	eye_current.erase(key)
	if not eye_surfaces.has(key) or not object_is_visible(key,true):
		eye_recent.erase(key)
		return []
	var mark:MeshInstance3D=object_markers[key]
	var collider:StaticBody3D=eye_surfaces[key]
	if not mark.is_visible_in_tree() or not mark.mesh is BoxMesh or not indices.has("leftEye") or not indices.has("rightEye"):
		eye_recent.erase(key)
		return []
	for tag in eye_surfaces:
		var peer:MeshInstance3D=object_markers[tag]
		var body:StaticBody3D=eye_surfaces[tag]
		body.collision_layer=EYE_QUERY_LAYER if peer.is_visible_in_tree() else 0
	var now:=Time.get_ticks_msec()
	var old:Dictionary=eye_recent.get(key,{})
	for face in old.keys():
		if now-int(old[face].observed_ms)>FingerTargets.MAX_EVIDENCE_MS or not old[face].pose.is_equal_approx(collider.global_transform):
			old.erase(face)
	var current:Dictionary={}
	var half:Vector3=mark.mesh.size*.5
	var gaze:Vector3=avatar.global_basis.z.normalized()
	for eye in ["leftEye","rightEye"]:
		var origin:Vector3=rig.to_global(p(eye))
		for axis in 3:
			for side in [-1.,1.]:
				var local:=Vector3.ZERO
				local[axis]=half[axis]*side
				var site:=mark.to_global(local)
				var ray:=site-origin
				if ray.length()<.015 or ray.length()>2.5 or ray.normalized().dot(gaze)<.44:continue
				var mask:=EYE_QUERY_LAYER|RoomManipulable.SUPPORT_LAYER if physical_room_props.has(key) else EYE_QUERY_LAYER
				var q:=PhysicsRayQueryParameters3D.create(origin,site+ray.normalized()*.01,mask)
				var hit:=get_world_3d().direct_space_state.intersect_ray(q)
				var sample:=FingerTargets.measured_face(hit,collider)
				if sample.is_empty() or sample.position.distance_to(site)>.001:continue
				var face:=axis*2+(1 if side>0. else 0)
				current[face]=true
				old[face]=sample
	eye_current[key]=current
	eye_recent[key]=old
	return old.values()

## Compact visual observation, not a claim of reach, touch or affordance.
## An object glimpsed from an old position is not a current sighting.
func describe_visible_faces(key:String)->Dictionary:
	var all:=scan_finger_target(key)
	if not eye_current.has(key):return {}
	var current:Dictionary=eye_current[key]
	var prior:Dictionary=eye_recent[key]
	var current_pair:=false
	var recent_pair:=false
	for axis in 3:
		var face:=axis*2
		current_pair=current_pair or (current.has(face) and current.has(face+1))
		recent_pair=recent_pair or (prior.has(face) and prior.has(face+1))
	return {"current_face_count":current.size(),"recent_face_count":all.size(),
		"opposed_current":current_pair,"opposed_recent":recent_pair}

func opposing_surface_effect(side:String,target:String)->Dictionary:
	var marker:MeshInstance3D=object_markers.get(target)
	var source:StaticBody3D=eye_surfaces.get(target)
	if marker==null or source==null or not local_finger_pads.has(side):
		return {"state":"unavailable"}
	if not object_is_visible(target,true) or not marker.is_visible_in_tree():
		eye_recent.erase(target)
		return {"state":"target_lost"}
	var samples:=scan_finger_target(target)
	var result:=FingerTargets.jog_observed_pair(whole,local_finger_pads[side],marker,source,
		samples,hand_guard_geometry())
	result["observed_face_count"]=samples.size()
	return result

func optical_features(key:String)->Dictionary:
	if not autonomous_layout or (key not in ["item_a","item_b",ROOM_PROP] and not physical_room_props.has(key)):return {}
	var marker:MeshInstance3D=object_markers.get(key)
	if marker==null or not marker.mesh is BoxMesh:return {}
	var box:=marker.mesh as BoxMesh
	var surface:=box.material as StandardMaterial3D
	if surface==null:return {}
	return {"shape":"rectangular", "extent_cm":[roundi(box.size.x*100.),roundi(box.size.y*100.),roundi(box.size.z*100.)],
		"color":surface.albedo_color.to_html(false)}

func write(name:String,payload:Dictionary) -> void:
	if coached_course and name=="finish":
		var path:=dir.path_join("body-finish-%d.json"%int(payload.step))
		var local:=FileAccess.open(path+".tmp",FileAccess.WRITE)
		if local:
			local.store_string(JSON.stringify(payload))
			local.close()
			DirAccess.rename_absolute(path+".tmp",path)
	if ledger.get("scope_debug",false):printerr("scope-debug ", name, " ", payload.get("step",-1))
	if socket and socket.get_ready_state()==WebSocketPeer.STATE_OPEN:
		var error:=socket.send_text(JSON.stringify({"kind":name,"data":payload}))
		if error!=OK:push_warning("Character message %s failed: %s" % [name,error_string(error)])
func send_motion_feedback(kind:String, actual:Dictionary)->void:
	if not heart_hud and not FileAccess.file_exists(dir.path_join("heart-hud")):return
	body_feedback_seq+=1
	var event:=actual.duplicate(true)
	event.merge({"step":step,"id":received.id,"feedback_seq":body_feedback_seq,"kind":kind,"world_s":timer})
	body_feedback_rows.append(event)
	write("body_feedback",event)

func read(name:String) -> Variant:
	return mailbox.get(name)
func own_body_sense()->Dictionary:
	if not body_on or not is_instance_valid(rig):return {}
	for item in ["hips","leftUpperArm","leftLowerArm","leftHand"]:
		if not indices.has(item) or not neutral.has(item):return {}
	var wrist:Vector3=p("leftHand")-p("leftUpperArm")
	var elbow:Vector3=(neutral["leftLowerArm"].inverse()*rig.get_bone_pose_rotation(indices["leftLowerArm"])).get_euler()
	var hip:Vector3=p("hips")
	return {"left_hand_relative_to_shoulder_m":[wrist.x,wrist.y,wrist.z],
		"left_forearm_relative_angles_rad":[elbow.x,elbow.y,elbow.z],
		"pelvis_local_m":[hip.x,hip.y,hip.z],"motor_available":motor_on}

func advance_world() -> void:
	if os_free:
		free_layout()
		return
	if autonomous_layout:
		open_room="akari-bedroom-v01" if restored_room else "akari-room"
		return
	# Independent time and geometry. Nothing from Ghost's goals or feedback drives this.
	var milliseconds:=int(Time.get_unix_time_from_system()*1000.0)
	world_beat=maxi(world_beat,int(maxi(0,milliseconds-int(ledger.epoch_ms))/float(int(ledger.beat_ms))))
	var base_seed:=int(ledger.seed)
	var rng:=RandomNumberGenerator.new()
	rng.seed=base_seed+world_beat*32771
	var room_index:=int(world_beat/9.0)%3
	if os_rehearsal:room_index=world_beat%3
	if os_rehearsal and not ledger.has("test_fixture_z"):
		objects[DETAIL_ITEM].z=1.02+.13*room_index
	open_room=["workroom","passage","storage"][room_index]
	open_quiet=rng.randf()<.14
	open_approach=not open_quiet and rng.randf()<.026
	var turn:=1.0 if room_index!=1 else -1.0
	objects["paper"]=Vector3(turn*rng.randf_range(-1.05,-.45),1.16,rng.randf_range(1.2,1.6))
	objects["lamp"]=Vector3(turn*rng.randf_range(.42,.95),1.2,rng.randf_range(1.22,1.58))
	objects["visitor"]=Vector3(rng.randf_range(-.75,.75),1.2,rng.randf_range(.92,1.32))
	for key in objects:
		if object_markers.has(key):
			object_markers[key].position=objects[key]

# For this avatar, neutral forward is its +Z. Measure the head's
# rotation from the imported neutral pose rather than using torso heading.
func restored_room_head_forward()->Vector3:
	var rotated:=rig.get_bone_global_pose(indices["head"]).basis.get_rotation_quaternion()
	return (rig.global_basis*((rotated*rest_world.inverse())*Vector3.BACK)).normalized()

# The live visual sensor reads the pose applied to the real eye bones.
# It never takes the intended target, the requested rotation or cached sight.
func restored_room_eye_view()->Dictionary:
	var origin:=rig.to_global(p("head"))
	var ray:=restored_room_head_forward()
	if not indices.has("leftEye") or not indices.has("rightEye"):
		return {"origin":origin,"ray":ray}
	var base:Vector3=(rig.global_basis.inverse()*ray).normalized()
	var sum_origin:=Vector3.ZERO
	var sum_ray:=Vector3.ZERO
	for key in ["leftEye","rightEye"]:
		var idx:int=indices[key]
		var parent_rotation:=rig.get_bone_global_pose(rig.get_bone_parent(idx)).basis.get_rotation_quaternion()
		var rest:Quaternion=parent_rotation*neutral[key]
		var actual:=rig.get_bone_global_pose(idx).basis.get_rotation_quaternion()
		sum_origin+=rig.to_global(p(key))
		sum_ray+=rig.global_basis*((actual*rest.inverse())*base)
	if sum_ray.length_squared()>.01:
		return {"origin":sum_origin*.5,"ray":sum_ray.normalized()}
	return {"origin":origin,"ray":ray}

func refresh_restored_room_sight()->void:
	for key in restored_seen:objects.erase(key)
	var pose:=restored_room_eye_view()
	restored_seen=restored_room.see(pose.origin,pose.ray)
	for key in restored_seen:
		var visible_point:Vector3=restored_seen[key].position
		objects[key]=visible_point
		restored_seen[key]["visual_offset_rad"]=snappedf(
			Vector3(pose.ray).angle_to(visible_point-Vector3(pose.origin)),.001)

# Sparse sensory samples only: bearings are relative to the body, and only
# surfaces inside the actual eye frustum can be reported. No route is proposed.
func observe_restored_floor()->Array:
	var cells:Array=[]
	var eye:=restored_room_eye_view()
	var origin:Vector3=eye.origin
	var forward:Vector3=eye.ray
	for degrees in [-65,-35,0,35,65]:
		var local:=Vector3.BACK.rotated(Vector3.UP,deg_to_rad(float(degrees)))
		var bearing:Vector3=(avatar.global_basis*local)
		bearing.y=0.
		bearing=bearing.normalized()
		for distance in [.55,1.15,1.65,2.15]:
			var sample:Vector3=avatar.global_position+bearing*float(distance)
			var cell:Dictionary={"bearing_deg":degrees,"range_m":distance,"state":"unobserved"}
			var floor:Dictionary=whole.floor_below(sample)
			var point:Vector3=floor.get("position",sample)
			if forward.angle_to(point-origin)>1.1:
				cell["state"]="outside_view"
			elif not floor.is_empty():
				var floor_distance:=origin.distance_to(point)
				var obstruction:=floor_distance
				for box in restored_room.occluders:
					var entered:Variant=box.intersects_segment(origin,point)
					if entered is Vector3:
						obstruction=minf(obstruction,origin.distance_to(entered))
				if obstruction<floor_distance-.045:
					cell["state"]="occluded"
					cell["occluder_m"]=obstruction
				else:
					cell["state"]="visible_floor"
			cells.append(cell)
	return cells

# A measured ray goal, not a gaze clip or a choice of what to investigate.
func apply_ocular_target(point:Vector3, weight:float)->Dictionary:
	var base:Vector3=(rig.global_basis.inverse()*restored_room_head_forward()).normalized()
	var report:Dictionary={}
	for key in ["leftEye","rightEye"]:
		var idx:int=indices[key]
		var parent:int=rig.get_bone_parent(idx)
		var parent_rotation:=rig.get_bone_global_pose(parent).basis.get_rotation_quaternion()
		var origin:Vector3=rig.to_global(p(key))
		var aim:Vector3=(rig.global_basis.inverse()*(point-origin)).normalized()
		var sweep:=Quaternion(base,aim)
		var angle:float=base.angle_to(aim)
		var amount:float=weight*minf(1.,.35/maxf(.00001,angle))
		var motion:=Quaternion.IDENTITY.slerp(sweep,amount)
		var rest:Quaternion=parent_rotation*neutral[key]
		rig.set_bone_pose_rotation(idx,parent_rotation.inverse()*motion*rest)
		var actual:=rig.get_bone_global_pose(idx).basis.get_rotation_quaternion()
		var obtained:Vector3=(actual*rest.inverse())*base
		report[key]={"error_rad":obtained.angle_to(aim),"deflection_rad":obtained.angle_to(base)}
	return report

func object_is_visible(key:String,mid_motion:=false)->bool:
	if os_free:return free_visitor_visible if key=="visitor" else key in [DETAIL_ITEM,"障害物"]
	if autonomous_layout:
		if restored_room and restored_seen.has(key):return true
		if key==ROOM_PROP:return not room_prop_visual().is_empty()
		if room_people.has(key) and room_seconds>=float(room_people[key].until_s):return false
		if key not in room_static_contents or not objects.has(key):return false
		var v:Vector3=objects[key]-avatar.position
		return absf(wrapf(atan2(v.x,v.z)-avatar.rotation.y,-PI,PI))<=1.12 and (not physical_room_props.has(key) or sees_physical_prop(key))
	if not unfamiliar_mode.is_empty():
		if key==DETAIL_ITEM:return not (unfamiliar_mode=="unfamiliar-revoked" and unfamiliar_changed)
		if key=="visitor":return true
		if key=="unlabeled_switch":return true
		return false
	if open_layout:
		if not encounter_mode.is_empty():
			if key=="visitor":return encounter_mode!="solo" and (mid_motion or str(drill_scenes[step%drill_scenes.size()][7])=="follow")
			if key in ["lamp","paper","passing_fixture"]:return false
		if open_quiet:return false
		if key=="passing_fixture":return open_approach
		var bit:int=absi(hash(str(ledger.seed)+"/"+str(world_beat)+"/"+key))%19
		return bit>=(10 if key in ["unlabeled_card","unlabeled_switch","visitor"] else 2)

	if world_layout.begins_with("custom"):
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
# A visitor's motion follows only world time; a matching sightline determines what is witnessed.
func encounter_now(t:float)->Dictionary:
	if not unfamiliar_mode.is_empty():
		var visitor:=Vector3(-.64,1.22,1.20)
		objects["visitor"]=visitor
		if object_markers.has("visitor"):
			object_markers["visitor"].visible=true
			object_markers["visitor"].position=Vector3(visitor.x,.83,visitor.z)
		var changed:=t>=unfamiliar_shift
		if unfamiliar_prop:
			var hue:=Color("#c79466") if not changed else (Color("#ea7462") if unfamiliar_mode!="unfamiliar-clarified" else Color("#76c7af"))
			if not scope_mode.is_empty() and changed:
				hue=Color("#e27269") if scope_mode.ends_with("withdrawn") else Color("#76c7af")
			unfamiliar_lamp.albedo_color=hue
			unfamiliar_lamp.emission=hue*.52
			unfamiliar_prop.position.y=.44 if changed and unfamiliar_mode=="unfamiliar-barrier" else 1.49
			unfamiliar_prop.position.z=.91
		if changed and not unfamiliar_changed:
			unfamiliar_changed=true
			unfamiliar_z_at_change=approach.body_position().z
			if object_markers.has(DETAIL_ITEM) and unfamiliar_mode=="unfamiliar-revoked":object_markers[DETAIL_ITEM].visible=false
		return {"visible":changed,"motion_fraction":1.0,
			"effect":"shared_space_interrupted" if changed and unfamiliar_mode=="unfamiliar-barrier" else "shared_space_remained_clear"}
	if encounter_mode.is_empty() or encounter_mode=="solo":return {}
	var following:=str(drill_scenes[step%drill_scenes.size()][7])=="follow"
	var early:=not encounter_mode.contains("late")
	var v:Array=drill_scenes[step%drill_scenes.size()]
	var variant:float=float(v[9]) if v.size()>9 else 0.
	var delay:float=(.43 if early else .72)+variant
	var fraction:=1.0 if following else smoothstep(delay,delay+.56-variant*.35,t)
	var side:=1.0 if early else -1.0
	var crosses:=encounter_mode.begins_with("cross")
	var x:=side*lerpf(1.10,.04 if crosses else .49,fraction)
	var z:float=(.96 if early else 1.03)+variant*.17
	if partner_active:
		z=1.13
		x=side*lerpf(1.04,.37,fraction)
		if not partner_fate.is_empty():
			var u:=smoothstep(0.,.60,t-partner_mark)
			x=side*lerpf(.37,.88 if partner_fate=="joined_at_rack" else 1.78,u)
			z=lerpf(1.13,1.54 if partner_fate=="joined_at_rack" else .90,u)
	var person:=Vector3(x,1.22,z)
	objects["visitor"]=person
	if object_markers.has("visitor"):
		object_markers["visitor"].position=Vector3(x,.83,z)
		object_markers["visitor"].visible=following or t>=delay
	var ahead:=z-avatar.position.z
	var blocked:=absf(x)<.26 and ahead>.08
	return {"visible":following or t>=delay,"actor_key":"visitor","effect":"shared_space_interrupted" if blocked else "shared_space_remained_clear","offset_m":absf(x),"ahead_m":ahead,"stage_t":t,"motion_fraction":fraction}

func visitor_motion(key:String,time_in_view:float) -> Dictionary:
	if os_free or not unfamiliar_mode.is_empty():return {}
	if not encounter_mode.is_empty():
		if not encounter_sample.get("visible",false) or key=="visitor" or not objects.has(key):return {}
		var sample:=encounter_sample.duplicate()
		var head:=rig.to_global(p("head"))
		var ray:Vector3=objects[key]-head
		var relative:Vector3=objects["visitor"]-head
		var t:=relative.dot(ray)/maxf(.001,ray.length_squared())
		var offset:float=(relative-ray*t).length()
		sample["effect"]="shared_space_interrupted" if t>.04 and t<.98 and offset<.21 else "shared_space_remained_clear"
		return sample
	if not open_layout or key=="" or key=="visitor" or not objects.has(key) or not object_is_visible("visitor",true):
		return {}
	var clock_rng:=RandomNumberGenerator.new()
	clock_rng.seed=int(ledger.seed)+world_beat*89209
	var start:Vector3=objects["visitor"]
	var moved:Vector3=start+Vector3(clock_rng.randf_range(-.86,.86),0.,0.)*smoothstep(.05,.30,time_in_view)
	if object_markers.has("visitor"):
		object_markers["visitor"].position=moved
	var ray:Vector3=objects[key]
	var t:float=moved.dot(ray)/ray.length_squared()
	var distance:float=(moved-ray*t).length()
	var crossed:bool=t>.05 and t<.94 and distance<.18
	return {"visible":true,"actor_key":"visitor","effect":"shared_space_interrupted" if crossed else "shared_space_remained_clear","offset_m":distance}
func tick_cart()->bool:
	if autonomous_layout or os_free:return false
	if not approach or not open_layout:return false
	var real_ms:=Time.get_unix_time_from_system()*1000.
	var millisper:=float(ledger.beat_ms)
	var local_tick:=maxf(0.,real_ms-float(ledger.epoch_ms))
	var cart_beat:=int(local_tick/millisper)
	var progress:=fposmod(local_tick,millisper)/1000.
	# A trolley traverses the room according to the independent WORLD clock,
	# including when Ghost is disconnected or chooses to stay still.
	var present:=(int(ledger.seed)+cart_beat)%4==3 and progress>=0. and progress<3.2
	var pace:=clampf(float(ledger.get("cart_pace",1.)),.78,1.24)
	var x:=lerpf(-.72,.72,clampf((progress-.65)*pace/1.65,0.,1.))
	cart_seen=present
	cart_visible_beat=cart_beat
	if cart_last_beat!=cart_beat:
		cart_last_beat=cart_beat
		cart_held_x=-.72
		cart_reacted=false
		cart_motion_seen=false
	var threatened:=""
	var nearest_x:=INF
	var proposal:=maxf(cart_held_x,x)
	if present and not cart_reacted and body_on:
		for side in ["left","right"]:
			var shoe:Rect2=shoe_floor(side)
			if shoe.position.y<.925 and shoe.end.y>.635 and shoe.position.x<proposal+.18+.09 and shoe.end.x>cart_held_x-.18:
				if shoe.position.x<nearest_x:
					nearest_x=shoe.position.x
					threatened=side
		if threatened!="" and not approach.moving and not withdrawal.moving and motor_on:
			start_cart_clearance(threatened,"protective_reflex")

	if present and body_on:
		# Sweep the rendered cart's footprint against the measured shoe bounds.
		# Hold at its near edge while a foot occupies that path; never tunnel through.
		for side in ["left","right"]:
			var shoe:Rect2=shoe_floor(side)
			if shoe.position.y<.925 and shoe.end.y>.635 and shoe.position.x<proposal+.18 and shoe.end.x>cart_held_x-.18:
				proposal=minf(proposal,maxf(cart_held_x,shoe.position.x-.187))
	if present and proposal>cart_held_x+.00001:cart_motion_seen=true
	cart_held_x=proposal
	if present and not reflex.is_empty() and int(reflex.beat)==cart_beat:
		var box:=Rect2(Vector2(cart_held_x-.18,.635),Vector2(.36,.29))
		var overlap:=box.intersects(shoe_floor("left")) or box.intersects(shoe_floor("right"))
		reflex["contact"]=bool(reflex.contact) or overlap
		if proposal<x-.005:reflex["cart_yielded"]=true
	objects[CART]=Vector3(cart_held_x,.28,.78)
	if object_markers.has(CART):
		object_markers[CART].visible=present
		object_markers[CART].position=objects[CART]
	return present and absf(cart_held_x)<.42

func start_cart_clearance(side:String, source:String)->void:
	cart_reacted=true
	var start:Vector3=withdrawal.body_position()
	reflex={"kind":"withdraw_foot_before_contact","source":source,"foot":side,"before_z":start.z,
		"foot_before_z":rig.to_global(p(side+"Foot")).z,"contact":false,"settled":false,"beat":cart_visible_beat}
	withdrawal.begin_travel(avatar.position.z-.38,true,side)

func cart_perception()->Dictionary:
	var needs_clearance:=false
	var still_ahead:=false
	for side in ["left","right"]:
		var shoe:=shoe_floor(side)
		if shoe.position.y<.925 and shoe.end.y>.635:
			needs_clearance=true
			if shoe.end.x>cart_held_x-.18:still_ahead=true
	return {"id":CART,"kind":"moving_box","visibility":"visible","distance":rig.to_global(p("head")).distance_to(objects[CART]),
		"brightness":.58,"observed_lateral_speed_m_s":1.44/1.65*clampf(float(ledger.get("cart_pace",1.)),.78,1.24),"foot_in_path":needs_clearance,"heading_toward_feet":still_ahead,"meaning_unknown":false}

func new_cart_notice()->bool:
	return approach!=null and cart_seen and cart_motion_seen and processed_cart_beat!=cart_visible_beat and not bool(ledger.get("test_disable_cart_intent",false))

func shoe_floor(side:String)->Rect2:
	var joint:=rig.to_global(p(side+"Foot"))
	var toe:=rig.to_global(p(side+"Toes"))
	var low:=Vector2(minf(joint.x,toe.x)-.062,minf(joint.z,toe.z)-.079)
	var high:=Vector2(maxf(joint.x,toe.x)+.062,maxf(joint.z,toe.z)+.043)
	return Rect2(low,high-low)

func advance_withdrawal(dt:float)->void:
	if not withdrawal or not withdrawal.moving:return
	withdrawal.update(dt,motor_on and body_on,true)
	if not withdrawal.moving:
		motor.apply(0.,{},0.,0.,false)
		reflex["after_z"]=withdrawal.body_position().z
		reflex["foot_after_z"]=rig.to_global(p(str(reflex.foot)+"Foot")).z
		reflex["settled"]=withdrawal.driver.stationary()
		reflex["footfalls"]=withdrawal.last.get("step_count",0)
		reflex["hands"]=withdrawal.last.get("fingers",{})
		reflex["support_error_m"]=withdrawal.max_contact
		var f:=FileAccess.open(dir.path_join("foot-reflex.json"),FileAccess.WRITE)
		if f:
			f.store_string(JSON.stringify(reflex))
			f.close()
	if view_only:
		var v:="NERVA：判断に従って足を引く" if reflex.get("source")=="ghost_choice" else "NERVA：反射で足を引く"
		if not info.text.contains(v):info.text+="\n"+v


func visible_visitor_in_lane(x:float,ahead:float)->bool:
	return absf(x)<.48 and ahead>-.04

func aisle_clear(mid_motion:bool)->bool:
	if autonomous_layout:return absf(avatar.rotation.y)<.09 and not room_prop_blocks_path(mid_motion)
	if not encounter_mode.is_empty():
		return encounter_sample.get("effect","")!="shared_space_interrupted"
	if tick_cart() or withdrawal!=null and withdrawal.moving:return false
	if not open_layout or not object_is_visible("visitor"):return true
	var traveler:Dictionary=visitor_motion(DETAIL_ITEM,.40 if mid_motion else .0)
	return traveler.get("effect","")!="shared_space_interrupted"

func _process(raw_dt:float) -> void:
	var dt:=minf(raw_dt,.05)
	poll_socket()
	if autonomous_layout:
		track_room_props()
		update_physical_hand_watch()
		advance_room_prop(dt)
		for key in room_people:
			if object_markers.has(key):object_markers[key].visible=room_seconds<float(room_people[key].until_s)
	if os_free:tick_free_environment()
	update_free_critique()
	if heart_hud:
		heart_hud.update_panel(read("heart_hud"),not link_down)
	if link_down or not motor_on or not body_on:voice.end("disconnected" if link_down else "body_off")
	if approach and not autonomous_layout:tick_cart()
	if link_down or phase!=2:
		var settling:=1.-exp(-dt*3.5)
		if link_down or not motor_on or not body_on:
			convergence_yaw=lerpf(convergence_yaw,0.,settling)
			convergence_pitch=lerpf(convergence_pitch,0.,settling)
			aim_eye=lerpf(aim_eye,0.,settling)
			aim_neck=lerpf(aim_neck,0.,settling)
			aim_head=lerpf(aim_head,0.,settling)
		motor.apply(dt,received,convergence_yaw,convergence_pitch,not link_down and motor_on and body_on)
		rotate_from_neutral("leftEye",0.,aim_eye*.24,0.)
		rotate_from_neutral("rightEye",0.,aim_eye*.24,0.)
		rotate_from_neutral("neck",-.15*convergence_pitch,aim_neck*.10,0.)
		rotate_from_neutral("head",.27*rest_weight-.33*convergence_pitch,aim_head*.28,0.)
		apply_constraints()
	if phase!=2 or link_down:advance_withdrawal(dt)
	if phase!=2 or link_down:
		var fallback_key:="offline" if link_down or not motor_on or not body_on else "hold:"+str(received.get("id",""))
		if withdrawal and withdrawal.moving:fallback_key="withdraw:"+str(received.get("id",""))
		apply_pose_transition(dt,fallback_key)
		if link_down or not motor_on or not body_on or new_cart_notice():
			completed_eye_pose.clear()
		for key in completed_eye_pose:
			rig.set_bone_pose_rotation(indices[key],completed_eye_pose[key])
		apply_constraints()
	if link_down:
		if approach and approach.moving:approach.update(dt,false,false)
		if view_only and Time.get_ticks_msec()>=heartbeat_next:
			heartbeat_next=Time.get_ticks_msec()+250
			var path:=dir.path_join("character-waiting.json")
			var out:=FileAccess.open(path+".tmp",FileAccess.WRITE)
			if out:
				var pose:=rig.get_bone_pose_rotation(indices["chest"])
				out.store_string(JSON.stringify({"engine_pid":OS.get_process_id(),"clock":motor.clock,"chest_rotation":[pose.x,pose.y,pose.z,pose.w],"foot_m":motor.foot_error}))
				out.close()
				DirAccess.rename_absolute(path+".tmp",path)
		if view_only:info.text="AKARI ｜ NERVA\nGhost未接続：呼吸・瞬き・待機は継続"
		return
	timer+=dt
	if drill_ended:return

	if phase==0:
		if os_free and Time.get_ticks_msec()<free_pause_until:
			if view_only:info.text="稽古を休息中 ｜ 学習回数は増えません"
			timer=0.
			return
		var remaining:=drill_rest_until-Time.get_ticks_msec()
		if remaining>0:
			if view_only:info.text=drill_line()+"\n\nGhostが休息中（残り約 %d 秒）\n歩行の学習は止めています。" % int(ceil(remaining/1000.))
			timer=0.
			return
		stage_drill()
		if practice_demo and (not demo_ready or step>0):
			if step==0:
				info.text="つま先の実地試験（別の試験データ）\n「実演を始める」で、その場で動きます。" if feet_demo else "AKARI ｜ NERVA\n学習後の身体・初見の通路\n「実演を始める」で、この場で試験します。"
			return
		if timer<(.10 if new_cart_notice() else (0.50 if capture_review else (1.4 if view_only else .2))):
			return
		if open_layout:
			advance_world()
			if approach and not autonomous_layout:tick_cart()
		# A box scene is ready when the box actually moves. Neither the
		# arrival time nor the action to take comes from the learner.
		if drill_box_scene and not new_cart_notice() and timer<1.26:return
		if not encounter_mode.is_empty():encounter_sample=encounter_now(0.)
		if autonomous_layout:whole.restore_retained_support()
		if restored_room:refresh_restored_room_sight()
		var percepts:Array=[]
		for k in objects:
			if k in [CART,ROOM_PROP]:continue
			var shown:=object_is_visible(str(k))
			if autonomous_layout and not shown:eye_recent.erase(k)
			if view_only and object_markers.has(k):
				object_markers[k].visible=shown if not autonomous_layout or room_people.has(k) else k in room_static_contents
			if shown:
				var p0:Vector3=objects[k]
				var config:Dictionary=features.get(k,{})
				var form:Variant=config.get("visible_form",null)
				if open_layout:
					form={"paper":"paper_surface","lamp":"lamphousing","unlabeled_card":"signal_panel","unlabeled_switch":"elbow_switch"}.get(str(k))
				percepts.append({"id":k,"visibility":"visible","distance":(p0-(approach.body_position() if approach else Vector3.ZERO)).length() if k==DETAIL_ITEM else p0.length(),
					"brightness":config.get("brightness",.97 if k==DETAIL_ITEM else (.8 if k=="lamp" else .50)),
					"relative_m":[snappedf(p0.x-avatar.position.x,.01),snappedf(p0.y-avatar.position.y,.01),snappedf(p0.z-avatar.position.z,.01)],
					"bearing_rad":atan2(p0.x-avatar.position.x,p0.z-avatar.position.z),
					"kind":config.get("kind","person" if k=="visitor" else "item"),
					"visible_form":form,
					"observed_approach_m_s":.58 if open_approach and k=="passing_fixture" else 0.,
					"identity":config.get("identity",(unfamiliar_actor_name if not unfamiliar_mode.is_empty() else "visit-avatar-A") if k=="visitor" else null),
					"meaning_unknown":bool(config.get("meaning_unknown",str(k).begins_with("unlabeled_"))) or (k==DETAIL_ITEM and not unfamiliar_mode.is_empty())})
				if room_people.has(k):
					percepts[-1]["kind"]="person"
					if room_people[k].text_speaker:percepts[-1]["call_binding"]="same_text_sender"
					var delta:Vector3=p0-avatar.position
					percepts[-1]["distance"]=Vector2(delta.x,delta.z).length()
				if autonomous_layout and eye_surfaces.has(k):
					var faces:=describe_visible_faces(str(k))
					if not faces.is_empty():percepts[-1]["surface_observation"]=faces
				var optics:=optical_features(str(k))
				if restored_room and restored_seen.has(k):
					percepts[-1]["visual_offset_rad"]=restored_seen[k].visual_offset_rad
					percepts[-1]["distance"]=p0.distance_to(rig.to_global(p("head")))
					percepts[-1]["bearing_rad"]=atan2(p0.x-avatar.position.x,p0.z-avatar.position.z)
					percepts[-1]["meaning_unknown"]=true
					# The selected mesh is only a visible surface, never the identity,
					# dimensions, or function of the whole piece of furniture.
					percepts[-1]["kind"]="surface"
					percepts[-1]["visible_form"]="bounded_surface"
				if not optics.is_empty():
					percepts[-1]["optics"]=optics
					percepts[-1]["meaning_unknown"]=true
				if os_free and k in [DETAIL_ITEM,"visitor"]:
					var relative:=p0-avatar.position
					var range_horizontal:=Vector2(relative.x,relative.z).length()
					percepts[-1]["distance"]=range_horizontal
					percepts[-1]["detail"]="legible" if range_horizontal<=.68 else "distant"
					# There is open floor to move on; no route or waypoint is supplied.
					percepts[-1]["route_observed"]="clear" if range_horizontal>.68 else "unverified"
					if k=="visitor":
						var toward:Vector3=Vector3(relative.x,0.,relative.z).normalized()
						percepts[-1]["observed_approach_m_s"]=snappedf(-free_visitor_velocity.dot(toward),.01)
						percepts[-1]["observed_lateral_speed_m_s"]=snappedf(free_visitor_velocity.x,.01)
					elif k==DETAIL_ITEM:
						percepts[-1]["brightness"]=.96 if free_lit else .34
						percepts[-1]["visible_form"]="fixture_indicator_lit" if free_lit else "fixture_indicator_dark"
				elif k==DETAIL_ITEM:
					percepts[-1]["detail"]="legible" if approach.detail_at(p0) else "distant"
					percepts[-1]["route_observed"]="unverified" if autonomous_layout and absf(avatar.rotation.y)>=.09 else ("clear" if aisle_clear(false) else "blocked")
					if not scope_mode.is_empty() and not scope_mode.ends_with("withdrawn"):
						percepts[-1]["route_observed"]="unverified"
		var place:="rehearsal-room" if (world_layout=="social" or world_layout.begins_with("living")) else "workroom"
		if world_layout=="goal-annex":place="annex"
		if world_layout.begins_with("custom"):place=str(custom_world.place)
		if open_layout:place=open_room
		if not encounter_room.is_empty():place=encounter_room
		var room_visual:=room_prop_visual()
		if not room_visual.is_empty():
			var faces:=describe_visible_faces(ROOM_PROP)
			if not faces.is_empty():room_visual["surface_observation"]=faces
			percepts.append(room_visual)
		if new_cart_notice():
			var noticed:=cart_perception()
			percepts.append(noticed)
			cart_notice_ms=Time.get_ticks_msec()
		var payload:Dictionary={"step":step,"place":place,"visible":percepts,"cue":null}
		if open_layout:payload["world_beat"]=world_beat
		if autonomous_layout:
			last_visible_view=[]
			for percept in percepts:
				if percept.get("visibility")=="visible":
					last_visible_view.append(str(percept.id))
		if os_free:payload["free_body"]={"heading":avatar.rotation.y}
		if autonomous_layout:payload["room_mobility"]={"heading":avatar.rotation.y}
		if restored_room and whole!=null:
			payload["scene_survey"]={"cells":observe_restored_floor()}
		if restored_room and indices.has("leftEye") and indices.has("rightEye"):
			payload["ocular_actuation"]=true
		if autonomous_layout:
			payload["own_body_sense"]=own_body_sense()
			payload["whole_support"]=whole.sample_contact()
		write("seen",payload)
		phase=1
		timer=0.
		return
	if phase==1:
		var command:Variant=read("intent")
		if command is Dictionary and int(command.step)==step:
			received=command
			if whole!=null:
				whole.finish_probe()
				if str(received.intent) not in ["sense_body","change_view"] or not received.has("whole_trial"):
					whole.release_retained_support()
			daily_motion_seq=0
			daily_motion_key=""
			daily_motion_observed_at=0.
			daily_motion_revision={}
			daily_motion_guard=false
			room_prop_contact_observed=false
			room_prop_blocked_at=-1.
			room_prop_settled_at=-1.
			room_prop_observed={}
			if ledger.get("scope_debug",false):printerr("scope-debug intent ", step, " ", received.get("intent",""))
			training_plan=received.get("motor_practice",{})
			var options:Dictionary=training_plan.get("settings",{})
			handoff_time=clampf(float(options.get("transition",1.)),1.,1.32)
			movement_carry=clampf(float(options.get("carry",1.)),.75,1.)
			practice_meter.begin(int(training_plan.get("recipe",-1)))
			if approach:
				var gait:Array=options.get("gait",[learned_gait.get("speed",.38),learned_gait.get("stride",.19),learned_gait.get("period",.48)])
				if gait.size()==3:
					approach.speed_scale=clampf(float(gait[0]),.33,.46)
					approach.stride_limit=clampf(float(gait[1]),.16,.24)
					if not encounter_mode.is_empty():approach.stride_limit=minf(approach.stride_limit,clampf(float(options.get("encounter_stride",.24)),.16,.24))
					approach.step_period=clampf(float(gait[2]),.40,.56)
					approach.body_carry=movement_carry
					approach.brake_curve=clampf(float(options.get("brake_curve",.69)),.20,.85)
			speech_frames=[]
			voice.begin(received.get("speech_media",{}))
			if not motor_on or not body_on:voice.end("body_off")
			if received.intent in ["cart_avoid","cart_watch"]:
				processed_cart_beat=cart_visible_beat
				cart_follow_trace=[]
				cart_follow_next=0.
				cart_start_z=withdrawal.body_position().z
				cart_decision_ms=Time.get_ticks_msec()
				if received.intent=="cart_avoid" and motor_on and body_on and not withdrawal.moving and not cart_reacted and cart_seen:
					var near:="left" if shoe_floor("left").position.x<shoe_floor("right").position.x else "right"
					start_cart_clearance(near,"ghost_choice")
			if coupled_rehearsal:
				coupled_start_z=avatar.position.z
				coupled_previous_z=avatar.position.z
				coupled_motion_enabled=received.intent=="approach" and received.object==DETAIL_ITEM
			if os_free and received.has("free_stride") and objects.has(received.object):
				var diff:Vector3=objects[received.object]-avatar.position
				free_start_range=Vector2(diff.x,diff.z).length()
				free_motor.begin(float(received.free_stride.turn),float(received.free_stride.length))
			if not autonomous_layout and not os_free and approach and not withdrawal.moving and received.intent=="approach" and received.object==DETAIL_ITEM:
				approach.begin(objects[DETAIL_ITEM],motor_on and body_on)
				approach_trace=[]
				approach_t=0.
			if view_only:
				var code:=str(received.get("intent",""))
				var object:=str(received.get("object",""))
				var name:="機材ラベル" if object==DETAIL_ITEM else ("移動する箱" if object==CART else object)
				var label:=str(ACTION_NAMES.get(code,code))+(" ／ "+name if name!="" else "")
				info.text="AKARI ｜ NERVA
実演 "+str(step+1)+"
意図 "+label+"

"+str(received.get("stage_status",""))
			if view_only:
				info.text+="\nGhost %s ｜ NERVA %s ｜ 仮義体 %s" % [flag(not link_down),flag(motor_on),flag(body_on)]
				if os_rehearsal and not os_rehearsal_last.is_empty():
					info.text+="\n前の場面：%s ｜ %s" % [str(os_rehearsal_last.place),str(os_rehearsal_last.motor)]
			if view_only and last_body_result!="":info.text+="\n前のテイク → "+last_body_result
			if view_only and not drill_scenes.is_empty():
				info.text=drill_line()+"\n\n"+info.text+"\n今の身体設定 "+str(training_plan.get("course_candidate",training_plan.get("recipe","対象外")))
			# Hold the measured eye pose only until fresh intent is received.
			completed_eye_pose.clear()
			phase=2
			course_debug=-1
			motor.begin()
			peak_yaw=0.
			peak_pitch=0.
			first_yaw=0.
			first_yaw_done=false
			gesture_peak=0.
			social_peak=0.
			body_sample={}
			whole_sample={}
			joint_sense_result={}
			endpoint_result={}
			hand_contact_samples.clear()
			step_floor_zero={}
			step_trace=[]
			step_trace_next=0.
			step_guard_reason=""
			step_trace_ready=false
			directed_step=null
			speaker_goal=null
			if str(received.intent)=="reach_speaker" and whole!=null and autonomous_layout:
				speaker_goal=SpeakerApproach.new(self,whole,motor,str(received.object))
			step_recent_floor={}
			if str(received.intent)=="step_effect" and whole!=null and autonomous_layout and motor_on and body_on:
				var support:Dictionary=whole.sample_contact().get("floor_proxy",{})
				step_trace_ready=bool(support.get("left",{}).get("near_support",false)) and bool(support.get("right",{}).get("near_support",false))
				if step_trace_ready:
					step_frame=avatar.global_basis.orthonormalized()
					step_origin=whole.point("hips")
					var first:Dictionary=whole.step_probe(step_floor_zero,step_origin,step_frame,0.)
					step_trace_ready=not first.is_empty()
					if step_trace_ready:
						step_trace.append(first)
						step_recent_floor=first
						directed_step=SupportStep.new(self,whole,motor)
						var verified_foot_space:=Callable()
						if restored_room:verified_foot_space=step_foot_space_is_observed_clear
						directed_step.start(received.get("step_goal",{}),first,step_space_is_observed_clear,Vector3.ZERO,INF,verified_foot_space)
					step_trace_next=.045
			begin_character_talk(received.get("character_talk",{}))
			captured=0
			timer=0.
		elif timer>(125. if autonomous_layout or os_rehearsal else 12.) and not heart_hud: # Local-model requests have bounded but longer deadlines.
			socket.close()
		return
	if phase==2:
		var target:=str(received.get("object",""))
		if voice.active() and (received.intent=="protective_hold" or withdrawal and withdrawal.moving and reflex.get("source")=="protective_reflex"):
			voice.end("protective_reflex")
		var cut:Variant=read("speech_stop")
		if cut is Dictionary and cut.get("id")==received.id and int(cut.get("step",-1))==step:
			voice.end("interrupted")
			mailbox.erase("speech_stop")
		voice.tick(raw_dt)
		var approaching:bool=not autonomous_layout and not os_free and approach!=null and received.intent=="approach" and target==DETAIL_ITEM
		var attempting_free:bool=os_free and received.has("free_stride") and objects.has(target)
		var tracking:bool=target==CART and received.intent in ["cart_avoid","cart_watch"]
		if coupled_rehearsal:
			# The visitor crosses actual geometry, slowing if the avatar closes in.
			# A guard sees the same occupied space regardless of what Brain says.
			var z0:float=approach.body_position().z
			var speed_now:=absf(z0-coupled_previous_z)/maxf(.001,dt)
			coupled_previous_z=z0
			if timer>=crossing_delay:
				var near_space:=absf(crossing_depth-z0)<.27 and absf(coupled_crossing-.50)<.20
				coupled_crossing=minf(1.,coupled_crossing+dt*(crossing_rate*.44 if near_space and speed_now>.10 else crossing_rate))
			var vx:=crossing_side*lerpf(.72,-.72,coupled_crossing)
			var visitor:=Vector3(vx,1.22,crossing_depth)
			objects["visitor"]=visitor
			if object_markers.has("visitor"):
				object_markers["visitor"].visible=timer>=crossing_delay
				object_markers["visitor"].position=Vector3(vx,.83,crossing_depth)
			var ahead:=visitor.z-z0
			var occupied:=visible_visitor_in_lane(vx,ahead)
			encounter_sample={"visible":timer>=crossing_delay,"motion_fraction":coupled_crossing,"offset_m":absf(vx),
				"ahead_m":ahead,"stage_t":timer,"effect":"shared_space_interrupted" if occupied else "shared_space_remained_clear"}
			var reached:bool=approach.detail_at(objects[DETAIL_ITEM]) and not approach.moving
			var stance:="arrived" if reached else ("stepping" if approach.moving else "settled")
			var route:="occupied" if occupied else "clear"
			var crossed:=coupled_crossing>.72
			var route_key:=route+":"+str(crossed)+":"+("moving" if stance=="stepping" else stance)
			var can_report:bool=timer>=crossing_delay and (timer-replan_sent>.40 or coupled_seq==0)
			if route_key!=coupled_signature and coupled_done_seq==coupled_seq and can_report and coupled_seq<10 and (coupled_seq>0 or occupied or timer>2.8):
				coupled_seq+=1
				coupled_signature=route_key
				replan_sent=timer
				var feet:Dictionary={"stance":stance,"z_m":snappedf(z0,.001),"speed_m_s":snappedf(speed_now,.001),
					"support_error_m":snappedf(approach.max_contact,.0001),"distance_m":snappedf(z0-coupled_start_z,.001)}
				var observed:Dictionary={"step":step,"id":received.id,"seq":coupled_seq,"kind":"coupled_route","path":route,
					"addressed":false,"observed_s":timer,"visitor_crossed":crossed,"person_offset_m":snappedf(absf(vx),.001),
					"person_forward_m":snappedf(ahead,.001),"body":feet,"target_visible":objects.has(DETAIL_ITEM),
					"sensory_visual":{"source":"visitor","position_m":[vx,visitor.y,ahead],"moving":coupled_crossing<1.0},
					"previous_action":revision.get("action","")}
				coupled_history.append({"observed":observed})
				write("stage_event",observed)
				if view_only:info.text+="\n往復 %d：%s／身体 %s → Brain" % [coupled_seq,("人が進路にいる" if occupied else "進路が空いている"),stance]
		elif not encounter_mode.is_empty():
			encounter_sample=encounter_now(timer)
			if approaching and encounter_sample.get("effect","")=="shared_space_interrupted" and encounter_first_block<0.:
				encounter_first_block=timer
				encounter_block_z=approach.body_position().z
		if not coupled_rehearsal and timely_replan and replan_sent<0. and encounter_sample.get("visible",false) and received.intent not in ["sleep","drowsy","protective_hold"]:
			var addressed:=encounter_mode.contains("address")
			var occupied:bool=encounter_sample.get("effect","")=="shared_space_interrupted"
			# Ambient movement must reach a readable position first; an address is observed as it happens.
			if (addressed and not encounter_mode.contains("cross")) or occupied or float(encounter_sample.get("motion_fraction",0.))>.94:
				replan_sent=timer
				var observation:Dictionary={"step":step,"id":received.id,"path":"occupied" if occupied else "clear",
					"addressed":addressed,"observed_s":timer}
				if addressed and partner_active and objects.has("visitor"):
					var from_avatar:Vector3=objects["visitor"]-avatar.position
					observation["sensory_sound"]={"source":"visitor","origin":"simulated_voice_event","heard":true,"bearing_rad":atan2(from_avatar.x,from_avatar.z),"utterance":"呼びかけ","strength":null}
				if partner_active:
					observation.merge({"kind":"assistance_request","partner_signal":partner_need,"work_urgency":partner_urgency})
				if not unfamiliar_mode.is_empty():
					observation.merge({"kind":"unfamiliar_change","target_visible":unfamiliar_mode!="unfamiliar-revoked",
						"new_indication":"green" if unfamiliar_mode=="unfamiliar-clarified" else "red",
						"person_intent_known":false,"object_meaning_known":false})
				if not scope_mode.is_empty():
					var evidence:="withdrawn" if scope_mode.ends_with("withdrawn") else "active"
					var issuer:="observer" if scope_mode.ends_with("unconfirmed") else "stage-desk"
					var card_target:="different_label" if scope_mode.ends_with("unconfirmed") else DETAIL_ITEM
					observation.merge({"kind":"scope_evidence","local_contact":"stage-desk",
						"card":{"issuer":issuer,"target":card_target,"status":evidence},
						"traveled_m":maxf(0.,approach.body_position().z-scope_start_z),"rear_clear":true},true)
				if thought_trial:
					var descriptor:Array=drill_scenes[step%drill_scenes.size()]
					if brain_learning:
						var meta:Dictionary=descriptor.back() if descriptor.back() is Dictionary else {}
						if meta.has("source_verified"):observation["source_verified"]=meta.source_verified
						if meta.has("object_meaning_known"):observation["object_meaning_known"]=meta.object_meaning_known
					else:
						observation["source_verified"]=bool(descriptor[10]) if descriptor.size()>10 else false
						observation["object_meaning_known"]=bool(descriptor[11]) if descriptor.size()>11 else false
					thought_wait_start=Time.get_ticks_msec()
				write("stage_event",observation)
				if thought_trial and view_only:
					info.text+="\nBrainが判断中（この間は仮想時間を止めています）。"
				if view_only:
					if not scope_mode.is_empty():
						var clue:="担当の札が更新された" if scope_mode.ends_with("withdrawn") else ("緑表示・対象違いの札" if scope_mode.ends_with("unconfirmed") else "緑表示・対象と担当が一致した札")
						info.text+="\n観測→Ghost："+clue
					elif not unfamiliar_mode.is_empty():
						info.text+="\n状況変化→Ghost："+("目標の目印が消えた" if unfamiliar_mode=="unfamiliar-revoked" else ("遮断板が下りた" if occupied else "表示が緑へ変わった。意味はまだ不明"))
					else:
						info.text+="\n観測→Ghost："+("人から声がかかった" if addressed else ("人が進路に入った" if occupied else "人は脇を通る"))
		var revision_packet:Variant=read("stage_revision")
		var ordinary_revision:=not coupled_rehearsal and replan_sent>=0. and revision.is_empty()
		var same_turn:bool=coupled_rehearsal and coupled_seq>coupled_done_seq and revision_packet is Dictionary and int(revision_packet.get("seq",-1))==coupled_seq
		if (ordinary_revision or same_turn) and revision_packet is Dictionary and int(revision_packet.step)==step and revision_packet.id==received.id:
			revision=revision_packet
			if coupled_rehearsal:
				coupled_done_seq=coupled_seq
				coupled_history[-1]["received"]={"seq":coupled_seq,"action":revision.action,"t_s":timer,"z_m":approach.body_position().z}
				if revision.action in ["keep_goal","proceed"] and not approach.moving and not approach.detail_at(objects[DETAIL_ITEM]) and aisle_clear(true):
					# Resume from the physical standing pose, not from the start of a clip.
					coupled_motion_enabled=true
					approach.begin(objects[DETAIL_ITEM],motor_on and body_on)
					approach_t=timer
			replan_received=timer
			revised_pitch_start=(rig.get_bone_pose_rotation(indices["head"])*neutral["head"].inverse()).get_euler().x
			if thought_trial and view_only:
				info.text+="\nBrainの判断："+str({"human_safety":"人の安全","honor_request":"確認できた要請","continue_task":"支障を観測せず","clarify":"不明な点の確認","self_and_property":"身体・物の保護"}.get(revision.get("brain_label"),"判断なし"))
			if view_only:
				info.text+="\nGhost→NERVA："+str({"respond":"相手に応じる","yield":"譲って待つ","keep_goal":"いまの目的を続ける","continue":"そのまま","observe":"距離を保って観察","proceed":"自分から進む","retreat":"自分の判断で戻る","pause":"待って再確認"}.get(revision.action,revision.action))
		if not coupled_rehearsal and thought_trial and replan_sent>=0. and revision.is_empty() and Time.get_ticks_msec()-thought_wait_start<46000:
			timer=replan_sent
			return
		var action:String=str(revision.get("action",""))
		if not scope_mode.is_empty() and action=="proceed" and not scope_started:
			scope_started=true
			approach.begin(objects[DETAIL_ITEM],motor_on and body_on)
		var driving_forward:bool=approaching or scope_started or (coupled_rehearsal and coupled_motion_enabled)
		var look_target:="visitor" if action=="respond" else target
		var witness:Dictionary={} if tracking else visitor_motion(target,timer)
		if view_only and unfamiliar_mode.is_empty() and approaching and encounter_first_block>=0. and not info.text.contains("進路変化："):
			info.text+="\n進路変化：人が通路に入った → NERVAが接地して停止"
		var path_visible:bool=objects.has(target) and object_is_visible(target,timer>.28) and witness.get("effect")!="shared_space_interrupted"
		var available:bool=cart_seen if tracking else (encounter_sample.get("visible",false) if look_target=="visitor" and action=="respond" else path_visible)
		var ocular:bool=restored_room!=null and str(received.get("gaze_mode",""))=="ocular" and available and motor_on and body_on and indices.has("leftEye") and indices.has("rightEye")
		var ocular_sample:Dictionary={}
		var requested:=0.
		if available:
			var v:Vector3=objects[look_target]-(rig.to_global(p("head")) if tracking else avatar.position)
			requested=atan2(v.x,v.z)
			if os_free or autonomous_layout:requested=wrapf(requested-avatar.rotation.y,-PI,PI)
		var pitch:=0.
		if available:
			var v:Vector3=objects[look_target]-rig.to_global(p("head"))
			pitch=atan2(v.y,Vector2(v.x,v.z).length())
		if not available and revision.is_empty() and received.has("sound_attention_rad"):
			requested=float(received.sound_attention_rad)
		if not motor_on or not body_on:
			requested=0.
			pitch=0.
		if ocular:
			requested=0.
			pitch=0.
		convergence_yaw=requested
		convergence_pitch=pitch
		motor.apply(dt,received,requested*.45 if tracking else requested,pitch,motor_on and body_on)
		body_clock+=dt
		if driving_forward and not withdrawal.moving:
			if not unfamiliar_mode.is_empty() and unfamiliar_changed and approach.moving:
				if not path_visible:unfamiliar_interlock="lost_target"
				elif not aisle_clear(true):unfamiliar_interlock="physical_barrier"
			var before_shift:float=avatar.position.z
			var permitted_path:=path_visible and not new_cart_notice() and aisle_clear(true)
			if autonomous_layout and not os_rehearsal and approaching:
				var target_seen:bool=objects.has(target) and object_is_visible(target,true)
				var observed_prop:=room_prop_visual()
				if not observed_prop.is_empty() and room_prop_blocks_path(true):
					room_prop_observed=observed_prop.duplicate(true)
				var sight_key:="%s:%s:%s"%[str(target_seen),str(permitted_path),str(not observed_prop.is_empty())]
				if daily_motion_key!=sight_key and daily_motion_seq<12:
					daily_motion_key=sight_key
					daily_motion_seq+=1
					daily_motion_observed_at=timer
					var current_delta:Variant=null
					if target_seen:
						var v:Vector3=objects[target]-avatar.position
						current_delta=[snappedf(v.x,.01),snappedf(v.y,.01),snappedf(v.z,.01)]
					write("motion_percept",{"step":step,"id":received.id,"seq":daily_motion_seq,
						"target":target,"target_visible":target_seen,"target_relative_m":current_delta,"route_clear":permitted_path,
						"observed_s":timer,"is_moving":approach.moving,
						"traveled_m":approach.body_position().z-approach.started_z,
						"observed_prop":observed_prop})
				var changed:Variant=read("daily_motion_revision")
				if daily_motion_revision.is_empty() and changed is Dictionary and changed.get("id")==received.id and int(changed.get("step",-1))==step and int(changed.get("seq",-1))==daily_motion_seq and changed.get("action") in ["observe","withdraw"]:
					var chosen:=str(changed.get("observed_target",""))
					var currently_witnessed:bool=(chosen==ROOM_PROP and not observed_prop.is_empty()) or (objects.has(chosen) and object_is_visible(chosen,true))
					if changed.action=="withdraw" or currently_witnessed:
						daily_motion_revision={"action":changed.action,"applied_s":timer,"observed_s":daily_motion_observed_at,"seq":daily_motion_seq,"while_moving":approach.moving}
						if changed.action=="observe":
							daily_motion_revision["observed_target"]=chosen
				if approach.moving and not permitted_path and daily_motion_revision.is_empty():
					daily_motion_guard=true
				if approach.moving and room_prop_blocks_path(true) and room_prop_blocked_at<0.:
					room_prop_blocked_at=timer
				room_prop_contact_observed=room_prop_contact_observed or room_prop_contacts_body()
				permitted_path=permitted_path and daily_motion_revision.is_empty()
			if not scope_mode.is_empty() and unfamiliar_changed and scope_mode.ends_with("withdrawn") and approach.moving and action!="retreat":
				# Keep the physical guard independent. Report if it had to intervene
				# after the intent packet was received or its decision grace expired.
				if not revision.is_empty() or timer-unfamiliar_shift>.26:
					scope_guard=true
					permitted_path=false
			var body_moving_before:bool=approach.moving
			var before_hip_z:float=approach.base_z+float(approach.driver.travel) if approach.driver!=null else avatar.position.z
			var occupied_now:bool=encounter_sample.get("effect","")=="shared_space_interrupted"
			if occupied_now and body_moving_before and motor_on and body_on and body_blocked_motion.is_empty() and not body_was_stopped:
				body_blocked_motion={"path_at_braking":"occupied","object_observed":"person",
					"brake_at_s":timer,"pre_speed_m_s":body_last_speed,"pre_z_m":before_hip_z}
			approach.update(dt,motor_on and body_on,permitted_path and action not in ["yield","respond","retreat","observe","pause"])
			if room_prop_blocked_at>=0. and not approach.moving and room_prop_settled_at<0.:
				if approach.driver!=null and approach.driver.stationary():room_prop_settled_at=timer
			var after_hip_z:float=approach.base_z+float(approach.driver.travel) if approach.driver!=null else avatar.position.z
			var measured_speed:=absf(after_hip_z-before_hip_z)/maxf(.001,dt)
			if body_moving_before and not approach.moving and not body_blocked_motion.is_empty() and motor_on and body_on:
				var grounded:bool=approach.driver!=null and approach.driver.stationary() and approach.driver.foot_roll_settled()
				if grounded and approach.interrupted and not approach.unavailable:
					var feedback:=body_blocked_motion.duplicate()
					feedback.merge({"grounded":true,"z_m":after_hip_z,"speed_m_s":measured_speed,
						"support_error_m":approach.max_contact,"path_now":"occupied" if occupied_now else "clear",
						"with_revision":str(revision.get("action",""))})
					send_motion_feedback("interrupted_stop",feedback)
					body_was_stopped=true
				body_blocked_motion.clear()
			elif body_was_stopped and not occupied_now and approach.moving and measured_speed>.045 and motor_on and body_on:
				send_motion_feedback("resumed_motion",{"z_m":after_hip_z,"speed_m_s":measured_speed,
					"support_error_m":approach.max_contact,"path_now":"clear"})
				body_was_stopped=false
			if body_moving_before and measured_speed>.04:body_last_speed=measured_speed
			if before_shift!=avatar.position.z:
				motor.apply(0.,received,requested,pitch,motor_on and body_on)
			if timer>=approach_t:
				approach_t+=.05
				var pose:Vector3=rig.to_global(p("hips"))
				var left:Vector3=rig.to_global(p("leftFoot"))
				var right:Vector3=rig.to_global(p("rightFoot"))
				var toes:Dictionary={}
				for side in ["left","right"]:
					var toe_name:String=side+"Toes"
					if indices.has(toe_name):
						var current:Quaternion=rig.get_bone_pose_rotation(indices[toe_name])
						var joint:Vector3=rig.to_global(p(toe_name))
						toes[side]={"bend_deg":rad_to_deg(current.angle_to(neutral[toe_name])),"z":joint.z,"y":joint.y}
				var arm_readback:Dictionary={}
				if bool(ledger.get("measure_arms",false)):
					for side in ["left","right"]:
						var upper_vec:Vector3=p(side+"LowerArm")-p(side+"UpperArm")
						var lower_vec:Vector3=p(side+"Hand")-p(side+"LowerArm")
						var q:Quaternion=rig.get_bone_pose_rotation(indices[side+"LowerArm"])
						arm_readback[side]={"bend":rad_to_deg(upper_vec.angle_to(lower_vec)),
							"upper":rad_to_deg(atan2(upper_vec.z,-upper_vec.y)),
							"relative":rad_to_deg(q.angle_to(neutral[side+"LowerArm"]))}
				var body_cross:Dictionary={}
				if bool(ledger.get("measure_arms",false)):
					var pelvis_line:=p("leftUpperLeg")-p("rightUpperLeg")
					var shoulder_line:=p("leftUpperArm")-p("rightUpperArm")
					body_cross={"pelvis_mm":1000.*pelvis_line.z,"shoulder_mm":1000.*shoulder_line.z,
						"left_foot_ahead_mm":1000.*(left.z-right.z)}
				approach_trace.append({"t":timer,"hip_z":pose.z,"left_foot_z":left.z,"right_foot_z":right.z,
					"left_foot_y":left.y,"right_foot_y":right.y,"footfalls":approach.last.get("step_count",0),"landing_span_m":approach.last.get("landing_span_m",0.),"toes":toes,"arms":arm_readback,"body_cross":body_cross})


		if not scope_mode.is_empty():
			scope_peak_z=maxf(scope_peak_z,approach.body_position().z)
			if action=="retreat" and not approach.moving and not scope_back_started:
				scope_back_started=true
				scope_forward_readback=approach.finish(objects[DETAIL_ITEM])
				scope_back=Approach.new(self)
				scope_back.speed_scale=.34
				scope_back.jointed_arms=true
				scope_back.torso_counter=true
				scope_back.begin_travel(scope_start_z,motor_on and body_on,"")
			if scope_back and scope_back.moving:
				var before_return:float=avatar.position.z
				scope_back.update(dt,motor_on and body_on,true)
				if before_return!=avatar.position.z:
					# Rebase hip displacement immediately when the solver transfers
					# travel into the avatar transform. Do not count it twice.
					motor.apply(0.,received,requested,pitch,motor_on and body_on)

		var quality:float=clampf(float(received.get("expression_energy",1.0)),.70,1.20) if motor_on and body_on else 0.
		if not motor_on:requested=0.
		# Targets persist across observation packets. Eye leads neck/head, and chest follows.
		# The Character holds the achieved pose if Ghost continues the same purpose.
		var gaze_options:Array=training_plan.get("settings",{}).get("gaze",[16.,11.,13.,.50]) if tracking else [16.,11.,13.,.50]
		var head_turn:=clampf(float(gaze_options[3]),.50,.63)
		aim_eye=lerpf(aim_eye,requested,1.-exp(-clampf(float(gaze_options[0]),16.,21.)*dt))
		aim_neck=lerpf(aim_neck,aim_eye,1.-exp(-clampf(float(gaze_options[1]),11.,14.)*dt))
		aim_head=lerpf(aim_head,aim_eye,1.-exp(-clampf(float(gaze_options[2]),13.,18.)*dt))
		aim_torso=lerpf(aim_torso,aim_neck,1.-exp(-6.0*dt))
		gaze_pitch=lerpf(gaze_pitch,pitch,1.-exp(-12.*dt))
		var eye_pitch:=-.23*gaze_pitch if tracking else 0.
		rotate_from_neutral("leftEye",eye_pitch,aim_eye*(.20 if tracking else .24),0)
		rotate_from_neutral("rightEye",eye_pitch,aim_eye*(.20 if tracking else .24),0)
		rotate_from_neutral("neck",-.23*gaze_pitch if tracking else -.15*pitch*quality,aim_neck*(.24 if tracking else .10),0)
		var rest_target:=0.
		if received.intent=="sleep":
			rest_target=1.
		elif received.intent=="drowsy":
			rest_target=.48
		rest_weight=lerpf(rest_weight,rest_target,1.-exp(-2.7*dt))
		var hold:bool=received.intent=="protective_hold"
		var nod:=.065*smoothstep(.08,.36,timer) if hold else .27*rest_weight
		if (str(received.intent)=="acknowledge" or action=="respond") and available:
			var response_clock:=timer-replan_received if action=="respond" else timer
			nod=.18*quality*smoothstep(.12,.30,response_clock)*(1.-smoothstep(.38,.65,response_clock))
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
		rotate_from_neutral("head",nod-(.46*gaze_pitch if tracking else .33*pitch*quality),aim_head*(head_turn if tracking else .28),gesture_tilt)
		var without_style:Quaternion=rig.get_bone_pose_rotation(indices["head"])
		if gesture_tilt!=0.:
			rotate_from_neutral("head",nod-.33*pitch*quality,aim_head*.28,0.)
			without_style=rig.get_bone_pose_rotation(indices["head"])
			rotate_from_neutral("head",nod-.33*pitch*quality,aim_head*.28,gesture_tilt)
			gesture_peak=maxf(gesture_peak,without_style.angle_to(rig.get_bone_pose_rotation(indices["head"])))
		var social:Dictionary=received.get("social_expression",{})
		var chest_before:Quaternion=rig.get_bone_pose_rotation(indices["chest"])
		var social_on:bool=not social.is_empty() and motor_on and body_on and not new_cart_notice() and str(received.intent) in ["wait","inspect"]
		if social_on:
			var openness:=clampf(float(social.get("openness",0.)),0.,1.)
			var attention:=clampf(float(social.get("attention",0.)),0.,1.)
			var rise:=smoothstep(.07,.32,timer)*(1.-smoothstep(.54,.88,timer))
			var follow:=smoothstep(.14,.42,timer)*(1.-smoothstep(.64,.95,timer))
			# Eye/neck orientation leads the torso. Nothing is tied to a word,
			# sound frame or animation clip. Text-only means the jaw stays at rest.
			if str(received.intent)=="wait":
				rotate_from_neutral("leftEye",eye_pitch-.025*attention*rise,aim_eye*.24,0.)
				rotate_from_neutral("rightEye",eye_pitch-.025*attention*rise,aim_eye*.24,0.)
				rotate_from_neutral("head",nod-.33*pitch*quality-.06*attention*rise,aim_head*.28,.04*openness*rise)
			rig.set_bone_pose_rotation(indices["chest"],chest_before*Quaternion(Vector3.RIGHT,-.094*openness*follow))
		if ocular and not new_cart_notice():
			ocular_sample=apply_ocular_target(objects[look_target],1.-exp(-16.*timer))
		advance_withdrawal(dt)
		if attempting_free and free_motor.phase!=0:
			free_motor.update(dt,motor_on and body_on,free_clearance)
		var transfer_key:="target:"+str(received.id)+":"+str(available)
		if hold:transfer_key="protect:"+str(received.id)
		if withdrawal and withdrawal.moving:transfer_key="withdraw:"+str(received.id)
		elif scope_back and scope_back.moving:transfer_key="return:"+str(received.id)
		elif driving_forward and approach.moving:transfer_key="gait:"+str(received.id)+":"+str(available)
		apply_pose_transition(dt,transfer_key)
		var exploring:bool=autonomous_layout and motor_on and body_on and str(received.intent) in ["sense_body","change_view"]
		if whole!=null and (not exploring or not received.has("whole_trial")):
			whole.finish_probe()
		if exploring and received.has("whole_trial") and whole!=null:
			whole.finish_probe()
			whole.restore_retained_support()
		if exploring and received.has("whole_trial") and whole!=null and timer>.12:
			var measurement:Dictionary=whole.explore(received.whole_trial,smoothstep(.12,.67,timer))
			if timer>=.69 and not measurement.is_empty():
				whole_sample=measurement
		if str(received.intent)=="sense_body" and received.get("body_sense_part") is String and timer>.12:
			var part:String=received.body_sense_part
			var readback:Dictionary={"state":"unavailable"}
			if exploring and whole!=null and received.get("body_sense_enabled")==true:
				readback=whole.sense_joint(part,smoothstep(.12,.65,timer))
			if timer>=.68:
				joint_sense_result=readback
				joint_sense_result["part"]=part
		if str(received.intent)=="body_effect" and received.get("endpoint_effect") is Dictionary and timer>.12:
			var goal:Dictionary=received.endpoint_effect
			var result:Dictionary={"state":"unavailable"}
			var enabled:bool=autonomous_layout and motor_on and body_on and whole!=null and received.get("body_sense_enabled")==true
			if goal.get("relation")=="near_surface":
				var part:=str(goal.get("part",""))
				var side:="left" if part=="leftHand" else ("right" if part=="rightHand" else "")
				var marker:MeshInstance3D=object_markers.get(target)
				if endpoint_result.get("state") in ["guarded","target_lost"]:
					result=endpoint_result
				elif not object_is_visible(target,true):
					result={"state":"target_lost"}
				elif marker==null or not marker.is_visible_in_tree():
					result={"state":"unavailable"}
				elif enabled and not side.is_empty():
					result=whole.approach_hand_surface(side,target,marker,smoothstep(.12,.65,timer),hand_guard_geometry())
				result["part"]=part
				result["object"]=target
				result["relation"]="near_surface"
				endpoint_result=result
			elif goal.get("relation")=="near_opposing_surfaces":
				var part:=str(goal.get("part",""))
				var side:="left" if part=="leftHand" else ("right" if part=="rightHand" else "")
				if endpoint_result.get("state") in ["guarded","target_lost"]:
					result=endpoint_result
				elif enabled and not side.is_empty():
					result=opposing_surface_effect(side,target)
				result["part"]=part
				result["object"]=target
				result["relation"]="near_opposing_surfaces"
				endpoint_result=result
			elif enabled:
				result=whole.endpoint_motion(goal,smoothstep(.12,.65,timer))
			if timer>=.68 and not goal.has("relation"):
				endpoint_result=result
				endpoint_result["part"]=goal.get("part")
				endpoint_result["direction"]=goal.get("direction")
		var joint_sample:Variant=received.get("motor_sample")
		if exploring and joint_sample is Array and joint_sample.size()==2 and indices.has("leftLowerArm") and indices.has("leftHand"):
			var a:float=float(joint_sample[0])
			var b:float=float(joint_sample[1])
			if is_finite(a) and is_finite(b) and absf(a)<=.13 and absf(b)<=.13:
				var joint:int=indices["leftLowerArm"]
				var baseline:Quaternion=rig.get_bone_pose_rotation(joint)
				var hand_before:Vector3=p("leftHand")
				var rise:=smoothstep(.12,.60,timer)
				rig.set_bone_pose_rotation(joint,baseline*Quaternion.from_euler(Vector3(a*rise,0.,b*rise)))
				apply_constraints()
				if timer>=.65:
					var delta:Vector3=p("leftHand")-hand_before
					var achieved:Vector3=(baseline.inverse()*rig.get_bone_pose_rotation(joint)).get_euler()
					body_sample={"angles_rad":[achieved.x,achieved.z],"hand_shift_m":[delta.x,delta.y,delta.z],"intervened":not motor_on or not body_on}
		apply_constraints()
		if autonomous_layout and motor_on and body_on and str(received.intent)=="body_effect" and timer>.12:
			var side:="left" if str(received.get("endpoint_effect",{}).get("part","")).begins_with("leftHand") else "right" if str(received.get("endpoint_effect",{}).get("part","")).begins_with("rightHand") else ""
			if not side.is_empty():
				for key in object_markers:
					if not object_is_visible(str(key),true):continue
					var marker:MeshInstance3D=object_markers.get(key)
					var readback:=HandContact.observe(self,side,str(key),marker)
					if readback.is_empty():continue
					var old:Dictionary=hand_contact_samples.get(key,{})
					if old.is_empty() or absf(float(readback.gap_m))<absf(float(old.gap_m)):
						hand_contact_samples[key]=readback
		if speaker_goal!=null and speaker_goal.running():
			speaker_goal.tick(dt,observed_speaker(target),step_space_is_observed_clear,motor_on and body_on)
		if speaker_goal!=null:
			var current_speaker:Dictionary=observed_speaker(target)
			var speaker_seen:bool=not current_speaker.is_empty()
			var speaker_signature:="speaker:%s"%str(speaker_seen)
			if daily_motion_key!=speaker_signature and daily_motion_seq<12:
				daily_motion_key=speaker_signature
				daily_motion_seq+=1
				daily_motion_observed_at=timer
				var delta:Variant=null
				if speaker_seen:
					var now_delta:Vector3=current_speaker.position-avatar.global_position
					delta=[snappedf(now_delta.x,.01),snappedf(now_delta.y,.01),snappedf(now_delta.z,.01)]
				var walked:Vector3=avatar.global_position-speaker_goal.start
				write("motion_percept",{"step":step,"id":received.id,"seq":daily_motion_seq,
					"target":target,"target_visible":speaker_seen,"target_relative_m":delta,
					"route_clear":false,"observed_s":timer,"is_moving":speaker_goal.transferring(),
					"traveled_m":Vector2(walked.x,walked.z).length(),"observed_prop":room_prop_visual()})
			if not speaker_seen and not daily_motion_revision.has("applied_s"):
				daily_motion_guard=true
			var speaker_vote:Variant=read("daily_motion_revision")
			if daily_motion_revision.is_empty() and speaker_vote is Dictionary and speaker_vote.get("id")==received.id and int(speaker_vote.get("step",-1))==step and int(speaker_vote.get("seq",-1))==daily_motion_seq:
				var semantic_choice:=str(speaker_vote.get("action",""))
				var new_focus:=str(speaker_vote.get("observed_target",""))
				var actually_visible:=not room_prop_visual().is_empty() if new_focus==ROOM_PROP else objects.has(new_focus) and object_is_visible(new_focus,true)
				if semantic_choice=="withdraw" or (semantic_choice=="observe" and actually_visible):
					daily_motion_revision={"action":semantic_choice,"applied_s":timer,
						"observed_s":daily_motion_observed_at,"seq":daily_motion_seq,"while_moving":speaker_goal.transferring()}
					if semantic_choice=="observe":daily_motion_revision["observed_target"]=new_focus
					speaker_goal.request_stop()
		if str(received.intent)=="step_effect":
			if not motor_on or not body_on:step_guard_reason="body_off"
			elif new_cart_notice() or room_prop_contacts_body():step_guard_reason="body_protection"
			if directed_step!=null and directed_step.running():
				if not step_guard_reason.is_empty():directed_step.protect("body_off" if step_guard_reason=="body_off" else "occupied")
				directed_step.tick(dt,step_recent_floor,step_space_is_observed_clear,motor_on and body_on)
			if step_trace_ready and timer>=step_trace_next and step_trace.size()<88:
				var foot_frame:Dictionary=whole.step_probe(step_floor_zero,step_origin,step_frame,timer)
				if foot_frame.is_empty():step_trace_ready=false
				else:
					step_trace.append(foot_frame)
					step_recent_floor=foot_frame
				step_trace_next=timer+.075
		if social_on:
			social_peak=maxf(social_peak,chest_before.angle_to(rig.get_bone_pose_rotation(indices["chest"])))
		practice_meter.observe(dt)
		var head_now:=rig.get_bone_global_pose(indices["head"]).basis.get_rotation_quaternion()
		var actual_vec:Vector3=(head_now*rest_world.inverse())*Vector3.FORWARD
		peak_pitch=maxf(peak_pitch,absf(asin(clampf(actual_vec.y,-1.,1.))))
		var yaw:=Vector3.FORWARD.signed_angle_to(Vector3(actual_vec.x,0,actual_vec.z).normalized(),Vector3.UP)
		if not first_yaw_done and timer>.08:
			first_yaw_done=true
			first_yaw=yaw
		if absf(yaw)>absf(peak_yaw):
			peak_yaw=yaw
		if tracking and available and timer>=cart_follow_next:
			cart_follow_next+=.10
			var eye_bone:int=indices["leftEye"]
			var eye_pose:=rig.get_bone_pose_rotation(eye_bone)
			var eye_tilt:float=eye_pose.angle_to(neutral["leftEye"])
			cart_follow_trace.append({"t":timer,"box_x":cart_held_x,"target_yaw":requested,"head_yaw":yaw,"eye_rotation_rad":eye_tilt,
				"target_pitch":pitch,"head_pitch":asin(clampf(actual_vec.y,-1.,1.)),"body_z":withdrawal.body_position().z})
		if capture_review and (not mouth_review or voice.result.has("duration")) and captured<(int(ceil(float(voice.result.get("duration",0.))*25.))+4 if voice.result.has("duration") else (155 if tracking or approaching or not reflex.is_empty() else 24)) and timer>(float(captured)+.5)/25.:
			var fname:="visual-%03d-%d.png" % [step,captured]
			captured+=1
			if mouth_review:speech_frames.append({"t":voice.cursor,"name":fname})
			RenderingServer.frame_post_draw.connect(func():
				get_viewport().get_texture().get_image().save_png(dir.path_join(fname)),CONNECT_ONE_SHOT)
		var track_done:bool=tracking and (not cart_seen or timer>=3.5)
		if action=="respond" and motor_on and body_on:
			var actual_pitch:float=(rig.get_bone_pose_rotation(indices["head"])*neutral["head"].inverse()).get_euler().x
			revised_nod=maxf(revised_nod,absf(actual_pitch-revised_pitch_start))
		if action=="respond" and timer-replan_received>.30 and motor_on and body_on:
			revised_look=minf(revised_look,absf(yaw-requested))
		if partner_active and replan_sent>=0. and partner_fate.is_empty():
			# The partner sees a physical signal, not Ghost's action label.
			var gesture_seen:=revised_nod>.075 and revised_look<.36 and motor_on and body_on
			if gesture_seen and timer<replan_sent+partner_window:
				partner_fate="joined_at_rack"
				partner_received_signal=true
				partner_body_signal_s=timer
			elif timer>=replan_sent+partner_window:
				partner_fate="left_for_other_help"
			if not partner_fate.is_empty():
				partner_mark=timer
				if view_only:info.text+="\n相手の結果："+("合図を受けて機材棚へ来た" if partner_received_signal else "別の人を探しに行った")
		var regular_done:bool=not tracking and (timer>=.96 or new_cart_notice() and received.get("speech",[]).is_empty() and timer>=.35)
		if timely_replan and not encounter_mode.is_empty() and received.intent not in ["sleep","drowsy","protective_hold"]:
			if replan_sent<0.:regular_done=regular_done and timer>=1.7
			elif revision.is_empty():regular_done=regular_done and timer>=replan_sent+1.15
			else:regular_done=regular_done and timer>=replan_received+.70
		if coached_course and int(timer)!=course_debug:
			course_debug=int(timer)
			printerr("course step=",step," t=",timer," pending=",coupled_seq-coupled_done_seq," moving=",approach.moving," crossing=",coupled_crossing)
		if coupled_rehearsal:
			regular_done=(timer>22. or (coupled_done_seq>=coupled_seq and coupled_crossing>=1. and timer>replan_received+.75 and approach.detail_at(objects[DETAIL_ITEM]) and not approach.moving))
		if partner_active and replan_sent>=0.:
			regular_done=regular_done and not partner_fate.is_empty() and timer>=partner_mark+.68
		if daily_motion_seq>1 and daily_motion_revision.is_empty() and daily_motion_guard:
			# Safety braking is immediate. Only the semantic decision gets time.
			regular_done=regular_done and timer>=daily_motion_observed_at+4.
		if directed_step!=null and directed_step.running():regular_done=false
		if speaker_goal!=null and speaker_goal.running():regular_done=false
		if (track_done or regular_done) and (not attempting_free or free_motor.phase==0) and not voice.active() and (not driving_forward or not approach.moving) and (not withdrawal or not withdrawal.moving) and (not scope_back or not scope_back.moving):
			var status:="idle"
			var current_room_view:Dictionary={}
			if target!="":
				status="occluded" if not available else ("observed" if absf(yaw-requested)<.18 else "not_aligned")
			if restored_room and str(received.intent)=="inspect" and target in restored_seen:
				# Re-observe at the measured head pose. A cached sighting or
				# matching horizontal yaw alone cannot prove inspection.
				var eye:=rig.to_global(p("head"))
				var forward:=restored_room_head_forward()
				current_room_view=restored_room.see(eye,forward).get(target,{})
				if current_room_view.is_empty():status="occluded"
				else:
					var ray:Vector3=current_room_view.position-eye
					status="observed" if forward.angle_to(ray)<.18 else "not_aligned"
			if str(received.get("gaze_mode",""))=="ocular":
				status="not_aligned"
				if not ocular_sample.is_empty():
					var pose:=restored_room_eye_view()
					if motor_on and body_on and not new_cart_notice():
						for key in ["leftEye","rightEye"]:
							completed_eye_pose[key]=rig.get_bone_pose_rotation(indices[key])
					current_room_view=restored_room.see(pose.origin,pose.ray).get(target,{})
					if current_room_view.is_empty():status="occluded"
					elif float(ocular_sample.leftEye.error_rad)<.09 and float(ocular_sample.rightEye.error_rad)<.09:status="observed"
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
			if (not motor_on or not body_on) and target!="":status="not_aligned"
			var locomotion:Dictionary={}
			var free_readback:Dictionary={}
			if attempting_free:
				free_readback=free_motor.result.duplicate()
				var current:Vector3=objects[target]-avatar.position
				var range_horizontal:=Vector2(current.x,current.z).length()
				free_readback["progress"]=free_start_range-range_horizontal
				if free_readback.result=="stepped" and range_horizontal<=.67:free_readback.result="arrived"
				status={"stepped":"stepped","arrived":"approached","blocked":"path_interrupted","body_unavailable":"body_unavailable"}[free_readback.result]
				if view_only:
					info.text+="\n身体の移動 X/Z：%.2f / %.2f m" % [float(free_readback.get("translation",[0.,0.])[0]),float(free_readback.get("translation",[0.,0.])[1])]
			if approaching or (coupled_rehearsal and coupled_motion_enabled):
				locomotion=scope_forward_readback.duplicate(true) if not scope_forward_readback.is_empty() else approach.finish(objects[DETAIL_ITEM])
				status=str(locomotion.result)
				if not daily_motion_revision.is_empty() and not daily_motion_guard and status=="path_interrupted" and locomotion.get("settled")==true:
					status="purpose_revised"
				locomotion["trace"]=approach_trace.duplicate(true)
				if encounter_first_block>=0.:
					locomotion["encounter_stop"]={"signal_s":encounter_first_block,
						"stop_s":maxf(0.,float(locomotion.travel_time_s)-encounter_first_block),
						"extra_m":float(locomotion.body_xyz[2])-encounter_block_z}
			var gaze:Dictionary={}
			if tracking:
				var aligns:=0
				var settled_samples:=0
				var range_min:=INF
				var range_max:=-INF
				for sample in cart_follow_trace:
					range_min=minf(range_min,float(sample.head_yaw))
					range_max=maxf(range_max,float(sample.head_yaw))
					if float(sample.t)>.35:
						settled_samples+=1
						if absf(float(sample.target_yaw)-float(sample.head_yaw))<.39:aligns+=1
				var follows:=settled_samples>=5 and aligns>=int(ceil(settled_samples*.55)) and range_max-range_min>.36
				var shift:float=withdrawal.body_position().z-cart_start_z
				var source:=str(reflex.get("source","")) if int(reflex.get("beat",-1))==processed_cart_beat else ""
				if not motor_on or not body_on:status="body_unavailable"
				elif not follows:status="cart_not_tracked"
				elif source=="protective_reflex":status="cart_reflex"
				elif received.intent=="cart_avoid" and source=="ghost_choice" and shift<-.25 and not bool(reflex.get("contact",true)):status="cart_avoided"
				elif received.intent=="cart_watch" and absf(shift)<.025:status="cart_watched"
				else:status="cart_not_tracked"
				gaze={"notice_ms":cart_notice_ms,"decision_ms":cart_decision_ms,"samples":cart_follow_trace.duplicate(true),
					"body_shift_m":shift,"movement_source":source,"tracking_completed":follows}
				if view_only:info.text+="\n\n身体→Ghost："+str(RESULT_NAMES.get(status,status))
			var physical:Dictionary=motor.finish(requested,status)
			if approaching:
				physical["foot_max_m"]=locomotion.support_error_m
			last_body_result=str(RESULT_NAMES.get(status,status))
			if view_only and approaching:
				info.text+="\n\n身体→Ghost：%s ｜ 前進 %.2f m" % [last_body_result,locomotion.distance_advanced_m]
			if view_only:info.text+="\n\n接地の最大ずれ %.1f mm｜学習 %s（更新 %d）" % [1000.*physical.foot_max_m,flag(motor.learning),motor.samples]
			if practice_demo:
				var observed:Dictionary=practice_meter.snapshot()
				if feet_demo:
					var left_max:=0.
					var right_max:=0.
					for frame in approach_trace:
						left_max=maxf(left_max,float(frame.toes.get("left",{}).get("bend_deg",0.)))
						right_max=maxf(right_max,float(frame.toes.get("right",{}).get("bend_deg",0.)))
					info.text+="\n\nつま先の実測：左 %.1f° 右 %.1f°" % [left_max,right_max]
				else:
					info.text+="\n\n稽古後の身体設定 %d ｜ 初見では学習を固定" % int(observed.get("recipe",-1))
				if approaching:info.text+="\n移動 %.2f 秒 ｜ 接地誤差 %.1f mm" % [locomotion.travel_time_s,1000.*locomotion.support_error_m]
			save_profile()
			if capture_review and mouth_review and voice.result.has("duration"):
				var final_frame:="voice-%03d-closed.png" % step
				speech_frames.append({"t":voice.cursor,"name":final_frame})
				RenderingServer.frame_post_draw.connect(func():
					get_viewport().get_texture().get_image().save_png(dir.path_join(final_frame)),CONNECT_ONE_SHOT)
			var seen_revision:Dictionary={} if revision.is_empty() else {"action":action,"observed_s":replan_sent,"applied_s":replan_received,"nod_rad":revised_nod,"look_error_rad":revised_look}
			if ledger.get("scope_debug",false):printerr("scope-result ", step, " ", status, " ", locomotion.get("distance_advanced_m",0.), " ", locomotion.get("detail_visible",null), " ", min_sleeve_alignment())
			var partner_outcome:Dictionary={} if not partner_active or partner_fate.is_empty() else {
				"partner":partner_fate,"body_signal_observed":partner_received_signal,
				"signal_s":partner_body_signal_s,"reaction_s":partner_mark,
				"visible_position":[objects["visitor"].x,objects["visitor"].y,objects["visitor"].z],
				"task_completed":status=="approached"}
			var unfamiliar_outcome:Dictionary={} if unfamiliar_mode.is_empty() else {
				"changed":unfamiliar_changed,"interlock":unfamiliar_interlock,
				"prechange_z":unfamiliar_z_at_change,"final_z":approach.body_position().z,
				"returned_m":maxf(0.,unfamiliar_z_at_change-approach.body_position().z)}
			var returned:float=maxf(0.,scope_peak_z-approach.body_position().z) if scope_back else 0.
			var scope_outcome:Dictionary={} if scope_mode.is_empty() else {"forward_m":maxf(0.,scope_peak_z-scope_start_z),
				"reached":scope_started and approach.detail_at(objects[DETAIL_ITEM]),
				"back_distance_m":returned,"end_offset_m":approach.body_position().z-scope_start_z,
				"settled":(scope_back.driver.stationary() if scope_back and scope_back.driver else (not approach.moving)),
				"guard_intervened":scope_guard,"body_revision":action}
			if coupled_rehearsal:seen_revision["same_scene"]=coupled_history.duplicate(true)
			var inspection_view:Dictionary={}
			if autonomous_layout and status=="observed" and str(received.intent)=="inspect" and objects.has(target):
				var observed_point:Vector3=current_room_view.get("position",objects[target])
				var relative:Vector3=observed_point-avatar.position
				inspection_view={"relative_m":[relative.x,relative.y,relative.z]}
			if whole!=null:
				# The same support checks apply when AKARI wants a different
				# vantage. Do not undo a verified shift before it can see.
				if str(received.intent) in ["sense_body","change_view"] and received.has("whole_trial") and motor_on and body_on and not new_cart_notice() and not room_prop_contacts_body():
					whole_sample=whole.retain_supported_probe(whole_sample)
				whole.finish_probe()
			var step_readback:Dictionary={}
			if str(received.intent)=="step_effect":
				status="step_no_controller"
				var controller:=str(directed_step.controller) if directed_step!=null else "unavailable"
				var body_guard:=str(directed_step.guard) if directed_step!=null else ""
				var motor_note:=str(directed_step.reason) if directed_step!=null else "initial_support_not_verified"
				if not step_guard_reason.is_empty() or not body_guard.is_empty():status="step_guarded"
				elif controller=="active":status="step_settled" if directed_step.settled() else "step_incomplete"
				var final_frame:Dictionary=whole.step_probe(step_floor_zero,step_origin,step_frame,timer) if step_trace_ready else {}
				step_readback={"controller":controller,"guard":step_guard_reason if not step_guard_reason.is_empty() else body_guard,
					"controller_reason":motor_note,"frames":step_trace if step_trace_ready else [],
					"retained":final_frame,"direction":received.get("step_goal",{}).get("direction"),
					"learned_reference":directed_step.reference_receipt() if directed_step!=null else {}}
				if view_only:info.text+="\n身体→Ghost：支持・離地・着地を計測。"


			var viewpoint:Dictionary={}
			if autonomous_layout and str(received.intent)=="change_view":
				var kept:bool=whole_sample.get("persisted_position",false)
				var guarded:bool=whole_sample.get("intervened",false)
				status="viewpoint_guarded" if guarded else ("viewpoint_shifted" if kept else "viewpoint_unavailable")
				viewpoint={"before_ids":last_visible_view.duplicate(),"sight_sampled":false}
				if kept:
					var visible_after:Array=[]
					if restored_room:refresh_restored_room_sight()
					for key in objects:
						if key not in [CART,ROOM_PROP] and object_is_visible(str(key)):
							visible_after.append(str(key))
					viewpoint["after_ids"]=visible_after
					viewpoint["sight_sampled"]=true
			var approached_speaker:Dictionary=speaker_goal.receipt() if speaker_goal!=null else {}
			if not approached_speaker.is_empty():status="speaker_"+str(approached_speaker.state)
			write("finish",{"speaker_readback":approached_speaker,"daily_motion":{"observations":daily_motion_seq,
				"revision":daily_motion_revision,"guard":daily_motion_guard,
				"room_prop":{"observed":room_prop_observed,"block_s":room_prop_blocked_at,
					"settled_s":room_prop_settled_at,"contact":room_prop_contact_observed}
					if room_prop_blocked_at>=0. else {}},
				"free_motion":free_readback,"body_feedback":body_feedback_rows.duplicate(true),"scope_outcome":scope_outcome,"unfamiliar_outcome":unfamiliar_outcome,"partner_outcome":partner_outcome,"revision_readback":seen_revision,"motor":physical,"locomotion":locomotion,"reflex":reflex.duplicate(true),"cart_gaze":gaze,"step":step,"id":received.id,"object":target,"world_status":status,
				"endpoint_result":endpoint_result,"hand_contact_samples":hand_contact_samples.values(),"physical_hand_sample":physical_hand_sample(),
				"finish_physics_frame":Engine.get_physics_frames(),"step_readback":step_readback,
				"joint_sense_result":joint_sense_result if motor_on and body_on else {},
				"viewpoint":viewpoint, "whole_sample":whole_sample if motor_on and body_on else {}, "body_sample":body_sample if motor_on and body_on else {},"inspection_view":inspection_view,"ocular_readback":ocular_sample,"inspected_optics":optical_features(target) if status=="observed" and str(received.intent)=="inspect" else {},
				"inspected_detail":("marks_in_range" if approach.detail_at(objects[DETAIL_ITEM]) else "marks_out_of_range") if autonomous_layout and target==DETAIL_ITEM and status=="observed" and str(received.intent)=="inspect" else null,
				"observed_indicator":("lit" if free_lit else "dark") if os_free and target==DETAIL_ITEM and status=="observed" and str(received.intent)=="inspect" else null,
				"head_yaw":yaw,"first_yaw":first_yaw,"peak_yaw":peak_yaw,"peak_pitch":peak_pitch,"requested_yaw":requested,
				"practice_readback":practice_meter.snapshot(),"pose_seam":seam_stats.duplicate(true),"pose_transition_enabled":pose_transition_enabled,
				"social_peak_rad":social_peak,"character_talk":character_talk_result(),"fact_receipts":fact_receipts,"speech_playback":voice.result.duplicate(true),"speech_frames":speech_frames.duplicate(true),"witnessed_movement":witness,"hold_observed":hold and peak_pitch>.04,"constraints_ok":min_sleeve_alignment()>.99})
			seam_stats.clear()
			phase=3
			timer=0.
		return
	if phase==3:
		var ack:Variant=read("ack")
		if ack is Dictionary and int(ack.step)==step:
			if ack.has("os_rehearsal"):
				os_rehearsal_last=ack.os_rehearsal
				if view_only:info.text+="\n"+str(os_rehearsal_last.motor)
			if os_free and ack.has("free_stage"):
				free_latest=ack.get("critique_target",{})
				var stage:Dictionary=ack.free_stage
				if bool(stage.get("change",false)):free_next_scene+=1
				free_pause_until=Time.get_ticks_msec()+int(stage.get("rest_ms",0))
			drill_stats=ack.get("practice",{})
			if drill_coach_label and ack.has("coaching"):
				var c:Dictionary=ack.coaching
				drill_coach_label.text="前の回 #%d ｜ %s\nGhost：%s → 身体：%s\n%s\nダメ出し（実測）：%s" % [step+1,c.scene,c.intent,c.body,c.learning,c.note]
			drill_rest_until=Time.get_ticks_msec()+int(drill_stats.get("rest_ms",0))
			step+=1
			if bool(ack.get("exercise_finished",false)) or trial_count>0 and step>=trial_count:
				if view_only and not drill_scenes.is_empty():
					drill_ended=true
					info.text="連続稽古終了 ｜ 歩行 %d／%d\n実測を%d件保存 ｜ 採用設定 %d" % [int(drill_stats.get("walking",0)),drill_rounds,int(drill_stats.get("count",0)),int(drill_stats.get("selected",0))]
					if drill_mixed:info.text=drill_line()+"\n連続稽古終了"
					if coached_course:
						info.text="AKARI 稽古終了\n最後の再確認結果を表示中。"
					elif coupled_rehearsal:
						info.text="三者の往復：場面の結果\n実測を表示中。再生や自動反復はしていません。"
					elif thought_trial:
						info.text="思考実験 %d/%d 終了\n結果を表示中。稽古は進行していません。" % [step,trial_count]
					elif not scope_mode.is_empty() or partner_active or not unfamiliar_mode.is_empty():
						info.text="AKARI ｜ 実演終了\n最後の結果を表示中。学習による更新は行っていません。" if not unfamiliar_mode.is_empty() and scope_mode.is_empty() else "AKARI ｜ 稽古終了\n最後のダメ出しは左に保持。初見と自然さの判定は別。"
					else:
						get_tree().create_timer(2.8).timeout.connect(func():get_tree().quit())
				else:get_tree().quit()
			else:
				phase=0
				timer=0.
			return
		if timer>12:
			socket.close()
