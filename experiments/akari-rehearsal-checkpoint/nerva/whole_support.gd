extends RefCounted
## Contact-aware exploration on the existing skeleton, no paths or motion clips.
## This is a kinematic support estimate, not load, force or verified gait.
const FLOOR_MASK:=524288
const JOINTS:=[
	["hips",Vector3.FORWARD],["chest",Vector3.RIGHT],["chest",Vector3.FORWARD],
	["neck",Vector3.UP],["leftUpperArm",Vector3.FORWARD],["leftLowerArm",Vector3.RIGHT],
	["rightUpperArm",Vector3.FORWARD],["rightLowerArm",Vector3.RIGHT],
	["leftUpperLeg",Vector3.RIGHT],["leftLowerLeg",Vector3.RIGHT],["leftFoot",Vector3.RIGHT],
	["rightUpperLeg",Vector3.RIGHT],["rightLowerLeg",Vector3.RIGHT],["rightFoot",Vector3.RIGHT]]
const LIMIT:=.075
const SITES:=["hips","leftHand","rightHand","leftToes","rightToes"]
var actor:Node3D
var calibrated:Dictionary={}
var surface_ready:=false
var temporary_offset:=Vector3.ZERO
const MAX_TRANSLATION:=.058
const MAX_ANCHOR_DRIFT:=.034

func _init(stage:Node3D)->void:
	actor=stage

func add_level_floor()->void:
	var floor:=StaticBody3D.new()
	floor.collision_layer=FLOOR_MASK
	floor.collision_mask=0
	var c:=CollisionShape3D.new()
	var shape:=BoxShape3D.new()
	shape.size=Vector3(12.,.10,12.)
	c.shape=shape
	floor.position.y=-.05
	floor.add_child(c)
	actor.add_child(floor)

func point(key:String)->Vector3:
	return actor.rig.to_global(actor.p(key))

func floor_below(position:Vector3)->Dictionary:
	var args:=PhysicsRayQueryParameters3D.create(position+Vector3.UP*.08,position-Vector3.UP*.30,FLOOR_MASK)
	return actor.get_world_3d().direct_space_state.intersect_ray(args)

func stance_state(contact:Dictionary)->Array:
	if not contact.has("left") or not contact.has("right"):return []
	var hip:=point("hips")
	var result:Array=[]
	for side in ["left","right"]:
		var delta:Vector3=actor.avatar.global_basis.inverse()*(point(str(side)+"Toes")-hip)
		var floor:Dictionary=contact[side]
		result.append_array([delta.x,delta.y,delta.z,float(floor.gap_m),
			1. if floor.near_support else 0.])
	return result

func sample_contact()->Dictionary:
	for axis in JOINTS:
		if not actor.indices.has(axis[0]):return {}
	for k in SITES:
		if not actor.indices.has(k):return {}
	var contact:Dictionary={}
	var components:Array=[]
	for side in ["left","right"]:
		var key:String=str(side)+"Toes"
		var position:=point(key)
		var hit:=floor_below(position)
		if hit.is_empty():continue
		var ground:Vector3=hit.position
		if not calibrated.has(key):
			# Neutral toe pivot offset, not measured pressure or whole sole.
			calibrated[key]=position.y-ground.y
		var gap:=position.y-ground.y-float(calibrated[key])
		contact[side]={"gap_m":snappedf(gap,.0001),"near_support":absf(gap)<.016,
			"point_xz":[position.x,position.z]}
		if absf(gap)<.016:components.append(Vector2(position.x,position.z))
	if contact.is_empty():return {}
	surface_ready=true
	var hip:=point("hips")
	var margin:Variant=null
	if not components.is_empty():
		# Small support envelope around measured toe pivots. No mass inference.
		var lo:Vector2=components[0]
		var hi:Vector2=components[0]
		for c in components:
			lo=lo.min(c)
			hi=hi.max(c)
		lo-=Vector2(.064,.215)
		hi+=Vector2(.064,.049)
		margin=minf(minf(hip.x-lo.x,hi.x-hip.x),minf(hip.z-lo.y,hi.y-hip.z))
	return {"floor_proxy":contact,"hip_support_margin_m":margin,"force_or_pressure":null,
		"available_axes":JOINTS.size(),"stance_state":stance_state(contact)}

func finish_probe()->void:
	if temporary_offset.length_squared()>0.:
		actor.avatar.global_position-=temporary_offset
		temporary_offset=Vector3.ZERO

func resolve_position(anchors:Dictionary)->Dictionary:
	# Position-based no-slip constraint at currently supporting toe probes.
	# With bilateral support, solve the shared translation instead of choosing
	# a walking direction. A toe that naturally lifts leaves the constraint.
	var candidates:Dictionary={}
	for side in anchors:
		var held:Vector3=anchors[side]
		var requested:Vector3=point(str(side)+"Toes")
		if requested.y-held.y<.017:
			candidates[side]=held-requested
	if candidates.is_empty():return {"supported":false}
	var proposed:=Vector3.ZERO
	for v in candidates.values():proposed+=v
	proposed/=float(candidates.size())
	var correction:=proposed.limit_length(MAX_TRANSLATION)
	var max_error:=0.
	var drift:Dictionary={}
	for side in candidates:
		var residual:Vector3=candidates[side]-correction
		drift[side]=residual.length()
		max_error=maxf(max_error,residual.length())
	return {"supported":max_error<=MAX_ANCHOR_DRIFT,"offset":correction,
		"anchor_drift_m":max_error,"anchor_drift_per_foot_m":drift,"anchor_count":candidates.size()}

func explore(values:Variant,intensity:float)->Dictionary:
	finish_probe()
	if not (values is Array) or values.size()!=JOINTS.size() or not surface_ready:return {}
	var base:Dictionary={}
	var before:Array[Vector3]=[]
	for site in SITES:before.append(point(site))
	var support0:=sample_contact()
	if support0.is_empty() or support0["hip_support_margin_m"]==null:return {}
	for i in JOINTS.size():
		var v:Variant=values[i]
		if not (v is float or v is int) or not is_finite(float(v)) or absf(float(v))>LIMIT:return {}
	for i in JOINTS.size():
		var channel:Array=JOINTS[i]
		var b:int=actor.indices[channel[0]]
		var old:Quaternion=actor.rig.get_bone_pose_rotation(b)
		if not base.has(b):base[b]=old
		actor.rig.set_bone_pose_rotation(b,old*Quaternion(channel[1],float(values[i])*intensity))
	actor.apply_constraints()
	var solve:=resolve_position(support_anchors_from_snapshot(support0,before))
	var correction:Vector3=solve.get("offset",Vector3.ZERO)
	if solve.get("supported",false):
		actor.avatar.global_position+=correction
		temporary_offset=correction
	var support1:=sample_contact()
	var blocked:bool=not solve.get("supported",false) or support1.is_empty() or support1.get("hip_support_margin_m")==null or float(support1["hip_support_margin_m"])<-.018
	for floor in support1.get("floor_proxy",{}).values():
		if float(floor["gap_m"])<-.025:blocked=true
	var displacement:Array=[]
	if blocked:
		finish_probe()
		for b in base:actor.rig.set_bone_pose_rotation(b,base[b])
		actor.apply_constraints()
		return {"intervened":true,"support":support1,"input_count":JOINTS.size()}
	for i in SITES.size():
		var v:Vector3=actor.avatar.global_basis.inverse()*(point(SITES[i])-before[i])
		displacement.append_array([v.x,v.y,v.z])
	# Read the applied local rotation after rig constraints; never echo the inputs.
	# A quaternion represents the actual combined rotation of a multi-axis bone.
	var joint_delta:Dictionary={}
	for channel in JOINTS:
		var key:String=channel[0]
		if joint_delta.has(key):continue
		var b:int=actor.indices[key]
		var q:Quaternion=(base[b].inverse()*actor.rig.get_bone_pose_rotation(b)).normalized()
		joint_delta[key]=[q.x,q.y,q.z,q.w]
	return {"intervened":false,"displacement_m":displacement,"support":support1,"input_count":JOINTS.size(),
		"joint_rotation_delta":joint_delta,
		"root_delta_m":[correction.x,correction.y,correction.z],"support_pivot_count":solve.anchor_count,
		"support_pivot_drift_m":solve.anchor_drift_m,"persisted_position":false,"start_stance":support0.stance_state,
		"end_stance":support1.stance_state,"anchor_drift_per_foot_m":solve.anchor_drift_per_foot_m}

func support_anchors_from_snapshot(state:Dictionary,before:Array[Vector3])->Dictionary:
	var anchors:Dictionary={}
	var contacts:Dictionary=state.get("floor_proxy",{})
	if contacts.get("left",{}).get("near_support",false):anchors.left=before[3]
	if contacts.get("right",{}).get("near_support",false):anchors.right=before[4]
	return anchors
