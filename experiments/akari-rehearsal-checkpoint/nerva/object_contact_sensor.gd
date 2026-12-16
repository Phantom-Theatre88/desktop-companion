extends RigidBody3D
## Physics-engine evidence for one observed object. Does not attach the object,
## apply a force, infer pressure, or decide whether to grasp.
const CONFIRM_FRAMES:=3
var selected:Dictionary={}
var report:Dictionary={}
var stable:=0
var missing:=0
var opposing:=false
const TRACK_FRAMES:=8
const MIN_LIFT:=.012
const MAX_DRIFT:=.007
var tracking:=0
var start_object:=Vector3.ZERO
var start_pair:=Vector3.ZERO
var last_held_height:Variant=null
var loss_frames:=0
var held_offset:=Vector3.ZERO
var terminal_retention:Dictionary={}

func watch(action_id:String,object_id:String,side:String,thumb:PhysicsBody3D,index:PhysicsBody3D)->bool:
	clear_watch()
	if action_id.is_empty() or object_id.is_empty() or side not in ["left","right"]:
		return false
	if not is_instance_valid(thumb) or not is_instance_valid(index) or thumb==index:
		return false
	if thumb.get_world_3d()!=get_world_3d() or index.get_world_3d()!=get_world_3d():
		return false
	selected={"action":action_id,"object":object_id,"side":side,
		"thumb":weakref(thumb),"index":weakref(index),
		"thumb_rid":thumb.get_rid(),"index_rid":index.get_rid()}
	max_contacts_reported=maxi(max_contacts_reported,16)
	can_sleep=false
	sleeping=false
	return true

func clear_watch()->void:
	selected.clear()
	report.clear()
	stable=0
	missing=0
	opposing=false
	_reset_retention()

func receipt(action_id:String,object_id:String)->Dictionary:
	if action_id!=selected.get("action") or object_id!=selected.get("object"):
		return {}
	if not is_instance_valid(selected.thumb.get_ref()) or not is_instance_valid(selected.index.get_ref()):
		return {}
	return report.duplicate(true)

static func opposition(a:Dictionary,b:Dictionary)->bool:
	var n:Vector3=a.normal
	var m:Vector3=b.normal
	var separation:Vector3=a.position-b.position
	if not n.is_finite() or not m.is_finite() or not separation.is_finite():
		return false
	if n.length_squared()<.5 or m.length_squared()<.5 or separation.length()<.004:
		return false
	var line:=separation.normalized()
	return n.normalized().dot(m.normalized())<-.6 and absf(n.normalized().dot(line))>.55 and absf(m.normalized().dot(line))>.55

func _integrate_forces(state:PhysicsDirectBodyState3D)->void:
	if selected.is_empty():return
	if not is_instance_valid(selected.thumb.get_ref()) or not is_instance_valid(selected.index.get_ref()):
		clear_watch()
		return
	var other_contacts:=0
	var thumb:Array[Dictionary]=[]
	var index:Array[Dictionary]=[]
	for i in state.get_contact_count():
		var id:=state.get_contact_collider(i)
		if id!=selected.thumb_rid and id!=selected.index_rid:
			other_contacts+=1
			continue
		var sample:Dictionary={"normal":state.get_contact_local_normal(i),
			"position":state.get_contact_local_position(i)}
		if id==selected.thumb_rid:thumb.append(sample)
		else:index.append(sample)
	var paired:=false
	for a in thumb:
		for b in index:
			if opposition(a,b):paired=true
	if paired:
		stable=mini(CONFIRM_FRAMES,stable+1)
		missing=0
		if stable>=CONFIRM_FRAMES:opposing=true
	else:
		stable=0
		missing=mini(CONFIRM_FRAMES,missing+1)
	var state_name:="opposing_contact" if opposing and paired else ("contact_uncertain" if opposing else "unconfirmed")
	if opposing and missing>=CONFIRM_FRAMES:
		opposing=false
		state_name="opposition_lost"
	elif report.get("state")=="opposition_lost" and not paired:
		state_name="opposition_lost"
	report={"action":selected.action,"object":selected.object,"side":selected.side,"state":state_name,
		"thumb_contact":not thumb.is_empty(),"index_contact":not index.is_empty(),
		"physics_frame":Engine.get_physics_frames(),"force_n":null,"grasp_confirmed":false}
	report["retention"]=_measure_retention(state,paired and opposing,not thumb.is_empty() or not index.is_empty(),other_contacts)

func _reset_retention()->void:
	tracking=0
	last_held_height=null
	loss_frames=0
	held_offset=Vector3.ZERO
	terminal_retention.clear()

## Shared upward motion under gravity, without third-party support.
## Does not apply any holding force or add a weld or joint.
func _measure_retention(state:PhysicsDirectBodyState3D,paired:bool,finger_contact:bool,other_contacts:int)->Dictionary:
	var measured:Dictionary={"state":"unverified","other_contacts":other_contacts}
	if freeze or custom_integrator or axis_lock_linear_x or axis_lock_linear_y or axis_lock_linear_z or state.total_gravity.y>=-.5 or state.get_contact_count()>=max_contacts_reported:
		_reset_retention()
		return measured
	var p:=state.transform.origin
	var a:PhysicsBody3D=selected.thumb.get_ref()
	var b:PhysicsBody3D=selected.index.get_ref()
	var pair:Vector3=(a.global_position+b.global_position)*.5
	if not p.is_finite() or not pair.is_finite():
		_reset_retention()
		return measured
	if not terminal_retention.is_empty():
		return terminal_retention.duplicate(true)
	if last_held_height!=null and other_contacts>0:
		# Third-party contact ends a fingers-only observation. Its presence
		# does not measure vertical support or identify what caused the contact.
		if paired:
			terminal_retention={"state":"external_contact_while_held","other_contacts":other_contacts}
			return terminal_retention.duplicate(true)
		# When contact and support arrive in the same tick we cannot order them.
		if float(last_held_height)-p.y < MIN_LIFT:
			_reset_retention()
			return measured
	if last_held_height!=null and paired and other_contacts==0:
		var offset_error:=((p-pair)-held_offset).length()
		if offset_error>MAX_DRIFT or loss_frames>=CONFIRM_FRAMES:
			_reset_retention()
			return {"state":"relative_slip","drift_m":snappedf(offset_error,.0001),"other_contacts":0}
		last_held_height=p.y
		loss_frames=0
		return {"state":"lifted_with_fingers_only","lift_m":snappedf(p.y-start_object.y,.0001),
			"pair_lift_m":snappedf(pair.y-start_pair.y,.0001),
			"drift_m":snappedf(offset_error,.0001),"other_contacts":0}
	if not paired or other_contacts>0:
		tracking=0
		if last_held_height!=null and not finger_contact:
			loss_frames+=1
			if loss_frames>=CONFIRM_FRAMES and float(last_held_height)-p.y>=MIN_LIFT:
				terminal_retention={"state":"separated_and_fell","fall_m":snappedf(float(last_held_height)-p.y,.0001),
					"other_contacts":other_contacts}
				return terminal_retention.duplicate(true)
		else:
			loss_frames=0
		return measured
	loss_frames=0
	if tracking==0:
		last_held_height=null
		start_object=p
		start_pair=pair
	var travel:=p-start_object
	var hand_travel:=pair-start_pair
	var drift:float=(travel-hand_travel).length()
	if drift>MAX_DRIFT:
		_reset_retention()
		return {"state":"relative_slip","drift_m":snappedf(drift,.0001),"other_contacts":other_contacts}
	tracking+=1
	if tracking>=TRACK_FRAMES and travel.y>=MIN_LIFT and hand_travel.y>=MIN_LIFT:
		last_held_height=p.y
		held_offset=p-pair
		return {"state":"lifted_with_fingers_only","lift_m":snappedf(travel.y,.0001),
			"pair_lift_m":snappedf(hand_travel.y,.0001),"drift_m":snappedf(drift,.0001),"other_contacts":other_contacts}
	return measured
