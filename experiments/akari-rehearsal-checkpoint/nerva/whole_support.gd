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
		"available_axes":JOINTS.size()}

func explore(values:Variant,intensity:float)->Dictionary:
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
	var support1:=sample_contact()
	var blocked:bool=support1.is_empty() or support1.get("hip_support_margin_m")==null or float(support1["hip_support_margin_m"])<-.018
	for floor in support1.get("floor_proxy",{}).values():
		if float(floor["gap_m"])<-.025:blocked=true
	var displacement:Array=[]
	if blocked:
		for b in base:actor.rig.set_bone_pose_rotation(b,base[b])
		actor.apply_constraints()
		return {"intervened":true,"support":support1,"input_count":JOINTS.size()}
	for i in SITES.size():
		var v:Vector3=point(SITES[i])-before[i]
		displacement.append_array([v.x,v.y,v.z])
	return {"intervened":false,"displacement_m":displacement,"support":support1,"input_count":JOINTS.size()}

