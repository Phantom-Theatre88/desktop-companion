extends RigidBody3D
## Physics-engine evidence for one observed object. Does not attach the object,
## apply a force, infer pressure, or decide whether to grasp.
const CONFIRM_FRAMES:=3
var selected:Dictionary={}
var report:Dictionary={}
var stable:=0
var missing:=0
var opposing:=false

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
	var thumb:Array[Dictionary]=[]
	var index:Array[Dictionary]=[]
	for i in state.get_contact_count():
		var id:=state.get_contact_collider(i)
		if id!=selected.thumb_rid and id!=selected.index_rid:continue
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
