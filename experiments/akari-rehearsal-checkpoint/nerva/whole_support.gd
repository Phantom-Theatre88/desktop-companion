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
var jog_baseline:Dictionary={}
var retained_support_pose:Dictionary={}
var retained_reference_angles:Dictionary={}
var retained_reference_toes:Dictionary={}
var probe_anchors:Dictionary={}
var probe_rotations:Dictionary={}
const MAX_TRANSLATION:=.058
const MAX_ANCHOR_DRIFT:=.034

var clearance:Callable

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
	if not jog_baseline.is_empty():
		for b in jog_baseline:
			actor.rig.set_bone_pose_rotation(b,jog_baseline[b])
		jog_baseline.clear()
		actor.apply_constraints()

func supported_chain()->Array:
	return ["hips","leftUpperLeg","leftLowerLeg","leftFoot","leftToes",
		"rightUpperLeg","rightLowerLeg","rightFoot","rightToes"]

func restore_retained_support()->void:
	for index in retained_support_pose:
		var transform:Array=retained_support_pose[index]
		actor.rig.set_bone_pose_rotation(index,transform[0])
		actor.rig.set_bone_pose_position(index,transform[1])
	if not retained_support_pose.is_empty():actor.apply_constraints()

func retain_supported_probe(measured:Dictionary)->Dictionary:
	# This is a continuation of safe whole-body exploration, never a footfall.
	# A provisional pose is not carried when a floor anchor moved or was lost.
	if measured.is_empty() or measured.get("intervened",true):return measured
	var before:Array=measured.get("start_stance",[])
	var after:Array=measured.get("end_stance",[])
	if before.size()!=10 or after.size()!=10 or temporary_offset.length()<.001:return measured
	var drift:Dictionary=measured.get("anchor_drift_per_foot_m",{})
	var held:=0
	for side in ["left","right"]:
		var i:=4 if side=="left" else 9
		if float(before[i])==1.:
			if float(after[i])!=1. or not drift.has(side) or float(drift[side])>.008:
				return measured
			if not probe_anchors.has(side):return measured
			var reference:Vector3=retained_reference_toes.get(side,probe_anchors[side])
			var toe:=point(side+"Toes")
			if Vector2(reference.x-toe.x,reference.z-toe.z).length()>.012:return measured
			if float(after[i-1])<-.012:return measured
			held+=1
	if held<1 or float(measured.get("support_pivot_drift_m",1.))>.008:return measured
	var end:Vector3=actor.avatar.global_position
	var start:Vector3=end-temporary_offset
	var pose:Dictionary={}
	for name in supported_chain():
		if not actor.indices.has(name):return measured
		var index:int=actor.indices[name]
		var angle:Quaternion=actor.rig.get_bone_pose_rotation(index)
		if not probe_rotations.has(index):return measured
		var reference:Quaternion=retained_reference_angles.get(index,probe_rotations[index])
		if angle.angle_to(reference)>.15:return measured
		pose[index]=[angle,actor.rig.get_bone_pose_position(index)]
	if retained_reference_toes.is_empty():
		retained_reference_toes=probe_anchors.duplicate()
		retained_reference_angles=probe_rotations.duplicate()
	retained_support_pose=pose
	# Consume the temporary undo rather than claiming a sampled offset stayed.
	temporary_offset=Vector3.ZERO
	var output:=measured.duplicate(true)
	output["persisted_position"]=true
	output["start_origin_m"]=[start.x,start.y,start.z]
	output["end_origin_m"]=[end.x,end.y,end.z]
	return output

func release_retained_support()->void:
	if retained_support_pose.is_empty():return
	# The existing leg solver may resume control without sliding the stance feet.
	restore_retained_support()
	for side in ["left","right"]:
		var key:String=side+"Foot"
		actor.motor.hold_anchor[side]=actor.rig.get_bone_global_pose(actor.indices[key]).origin
	retained_support_pose.clear()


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

## A separate NERVA calibration port. Existing motor learning remains 14 inputs.
## No path, animation sequence, or policy is defined here.
func joint_inventory()->Dictionary:
	var result:Dictionary={}
	for channel in JOINTS:
		var part:String=channel[0]
		if not actor.indices.has(part):continue
		if not result.has(part):result[part]=[]
		result[part].append(channel[1])
	if actor.rig==null:return result
	for part in actor.indices:
		if result.has(part):continue
		var reference:=Vector3.RIGHT
		if part in ["leftShoulder","rightShoulder"]:
			reference=Vector3.FORWARD
		elif part in ["leftEye","rightEye"]:
			reference=Vector3.UP
		elif part.begins_with("left") or part.begins_with("right"):
			var side:="left" if part.begins_with("left") else "right"
			var suffix:String=part.substr(side.length())
			# Wrist and finger bend axes follow the measured width across the palm.
			# Project off each finger segment so an offset bends it rather than twisting it.
			if suffix=="Hand" or suffix.begins_with("Thumb") or suffix.begins_with("Index") or suffix.begins_with("Middle") or suffix.begins_with("Ring") or suffix.begins_with("Little"):
				if not actor.indices.has(side+"IndexProximal") or not actor.indices.has(side+"LittleProximal"):continue
				var width:=point(side+"LittleProximal")-point(side+"IndexProximal")
				var i:int=actor.indices[part]
				var distal:Vector3=point(part)-actor.rig.to_global(actor.rig.get_bone_global_pose(actor.rig.get_bone_parent(i)).origin)
				if suffix=="Hand":distal=point(side+"IndexProximal")-point(part)
				if distal.length_squared()<.000001 or width.length_squared()<.000001:continue
				width=width.slide(distal.normalized())
				if width.length_squared()<.000001:continue
				reference=(actor.avatar.global_basis.inverse()*width).normalized()
		var pose:Transform3D=actor.rig.get_bone_global_pose(actor.indices[part])
		var pivot:Basis=(actor.rig.global_basis*pose.basis).orthonormalized()
		result[part]=[(pivot.inverse()*(actor.avatar.global_basis*reference)).normalized()]
	return result

## NERVA owns the small calibration input. Ghost only specifies where to feel.
## The measured landmark is the wrist pivot or the model's toe-tip end bone.
var toe_tip_offsets:Dictionary={}

func toe_tip(part:String,i:int)->Variant:
	if toe_tip_offsets.has(part):return toe_tip_offsets[part]
	# Some VRM end nodes are not retained as Godot bones. Read the actual
	# neutral toe-tip marker from the same asset, not a guessed foot length.
	var bytes:=FileAccess.get_file_as_bytes("res://assets/pixiv-baseline.vrm")
	if bytes.size()<20:return null
	var data:Variant=JSON.parse_string(bytes.slice(20,20+bytes.decode_u32(12)).get_string_from_utf8())
	if not data is Dictionary:return null
	var name:String=actor.rig.get_bone_name(i)
	var nodes:Array=data.get("nodes",[])
	for node in nodes:
		if node.get("name")!=name:continue
		for child in node.get("children",[]):
			var end:Dictionary=nodes[int(child)]
			var xyz:Variant=end.get("translation")
			if end.get("name")!=name+"_end" or not xyz is Array or xyz.size()!=3:continue
			var local:=Vector3(float(xyz[0]),float(xyz[1]),float(xyz[2]))
			if not local.is_finite() or local.length()<.01 or local.length()>.15:return null
			toe_tip_offsets[part]=local
			return local
	return null

func landmark(i:int,local:Vector3)->Vector3:
	return actor.rig.to_global(actor.rig.get_bone_global_pose(i)*local)

## Solve requested Cartesian effect with the current rig Jacobian, not a stored
## limb movement. A guarded or unachievable effect is never replaced by a pose.
func endpoint_motion(goal:Dictionary,intensity:float)->Dictionary:
	finish_probe()
	var part:String=str(goal.get("part",""))
	var direction:String=str(goal.get("direction",""))
	var dirs:Dictionary={"up":Vector3.UP,"down":Vector3.DOWN,"forward":Vector3.BACK,"back":Vector3.FORWARD}
	if not part in ["leftHand","rightHand","leftToes","rightToes"] or not dirs.has(direction):
		return {"state":"unavailable"}
	var i:int=actor.indices.get(part,-1)
	if i<0 or not surface_ready:return {"state":"unavailable"}
	var frame:Basis=actor.avatar.global_basis
	var local:Variant=toe_tip(part,i) if part.ends_with("Toes") else Vector3.ZERO
	if not local is Vector3:return {"state":"unavailable"}
	var origin:=landmark(i,local)
	var reference:Vector3=dirs[direction]
	var distance:=.004 if part.ends_with("Toes") else .012
	var sample:=_bounded_endpoint_jog(part,i,origin,frame,reference*distance,intensity)
	if sample.get("state")!="measured":return sample
	var after:=landmark(i,local)
	if part.ends_with("Toes"):
		var ground:=floor_below(after)
		if ground.has("position") and after.y<float(ground.position.y)-.001:
			finish_probe()
			return {"state":"guarded"}
	var delta:=frame.inverse()*(after-origin)
	return {"state":"measured","delta_m":[delta.x,delta.y,delta.z],
		"rotation_delta":sample.get("joint_rotation_delta",{})}

func _bounded_endpoint_jog(part:String,i:int,origin:Vector3,frame:Basis,target:Vector3,intensity:float)->Dictionary:
	var inv:=joint_inventory()
	var channels:Array=[]
	var columns:Array[Vector3]=[]
	var cursor:int=i if part.ends_with("Toes") else actor.rig.get_bone_parent(i)
	# A toe goal bends the forefoot in place. Translating the foot/stepping is
	# a different effect; do not move the supporting ankle to simulate toe bend.
	var lower_limit:int=actor.indices.get(part,-1) if part.ends_with("Toes") else actor.indices.get("chest",-1)
	while cursor>=0 and (cursor!=lower_limit or part.ends_with("Toes")):
		for key in inv:
			if actor.indices[key]!=cursor:continue
			var x:Transform3D=actor.rig.get_bone_global_pose(cursor)
			var pivot:Vector3=actor.rig.to_global(x.origin)
			var basis:Basis=(actor.rig.global_basis*x.basis).orthonormalized()
			for axis in inv[key]:
				var gradient:Vector3=frame.inverse()*((basis*axis).cross(origin-pivot))
				channels.append([key,axis])
				columns.append(gradient)
		if cursor==lower_limit:break
		cursor=actor.rig.get_bone_parent(cursor)
	if columns.is_empty():return {"state":"unavailable"}
	var values:Array=[]
	values.resize(columns.size())
	values.fill(0.)
	var scale:=.002
	for c in columns:scale+=c.length_squared()
	for _pass in 42:
		var residual:=target
		for j in columns.size():residual-=columns[j]*float(values[j])
		for j in columns.size():
			values[j]=clampf(float(values[j])+.77*(columns[j].dot(residual)-.00008*float(values[j]))/scale,-LIMIT,LIMIT)
	# Read actual displacement after floor/contact and rig constraints, including root correction.
	var offsets:Dictionary={}
	for j in channels.size():
		var key:String=channels[j][0]
		if not offsets.has(key):offsets[key]=[]
		offsets[key].append(float(values[j])*intensity)
	var sample:=jog(offsets)
	if sample.is_empty():return {"state":"unavailable"}
	if sample.get("intervened",true):return {"state":"guarded"}
	sample["state"]="measured"
	return sample

const HandSurface=preload("res://nerva/hand_contact.gd")
const ArmClearance=preload("res://nerva/arm_clearance.gd")

## Small fixed-stance reach. This is a measured motor primitive, not a decision,
## a grasp, or a promise of whole-arm obstacle avoidance.
func approach_hand_surface(side:String,object_key:String,marker:MeshInstance3D,intensity:float,boxes:Array=[])->Dictionary:
	finish_probe()
	if side not in ["left","right"] or not surface_ready or not is_finite(intensity) or intensity<0. or intensity>1.:
		return {"state":"unavailable"}
	var tip:Variant=HandSurface.fingertip(actor,side)
	if marker==null or not tip is Vector3:return {"state":"unavailable"}
	var sample:=HandSurface.surface_sample(marker,tip)
	if sample.is_empty():return {"state":"unavailable"}
	var before:=float(sample.gap_m)
	if before<0.:return {"state":"guarded"}
	if before<=HandSurface.TOLERANCE:
		return {"state":"near_surface","object":object_key,"gap_before_m":before,"gap_after_m":before}
	var extent:Vector3=(marker.mesh as BoxMesh).size*.5
	var nearest:=marker.to_global(marker.to_local(tip).clamp(-extent,extent))
	var frame:Basis=actor.avatar.global_basis
	# Do not aim inside the target; keep a positive margin at the measured tip.
	var target:Vector3=frame.inverse()*(nearest-tip).limit_length(minf(.035,before-.002))
	var index:int=actor.indices.get(side+"IndexDistal",-1)
	if index<0:return {"state":"unavailable"}
	var arm_before:=ArmClearance.sample(actor,side)
	var result:=_bounded_endpoint_jog(side+"Hand",index,tip,frame,target,intensity)
	if result.get("state")!="measured":return result
	var guards:=boxes.duplicate()
	if not guards.has(marker):guards.append(marker)
	if ArmClearance.crossed(arm_before,ArmClearance.sample(actor,side),guards):
		finish_probe()
		return {"state":"guarded","guard_reason":"arm_clearance"}
	var after:Variant=HandSurface.fingertip(actor,side)
	if not after is Vector3:
		finish_probe()
		return {"state":"unavailable"}
	var witness:=HandSurface.surface_sample(marker,after)
	if witness.is_empty():
		finish_probe()
		return {"state":"unavailable"}
	if float(witness.gap_m)<0. or HandSurface.crosses_box(marker,tip,after):
		finish_probe()
		return {"state":"guarded"}
	for node in boxes:
		if not node is MeshInstance3D or not node.mesh is BoxMesh or not node.is_visible_in_tree():continue
		var rigid:=HandSurface.surface_sample(node,tip)
		if rigid.is_empty() or HandSurface.crosses_box(node,tip,after):
			finish_probe()
			return {"state":"guarded"}
	var gap:=float(witness.gap_m)
	if gap>=before:
		finish_probe()
		return {"state":"no_progress","object":object_key,"gap_before_m":before,"gap_after_m":before}
	return {"state":"near_surface" if gap<=HandSurface.TOLERANCE else "gap_reduced",
		"object":object_key,"gap_before_m":before,"gap_after_m":gap}

func sense_joint(part:String,intensity:float)->Dictionary:
	if not is_finite(intensity) or intensity<0. or intensity>1.:return {"state":"unavailable"}
	var inventory:=joint_inventory()
	if not inventory.has(part):return {"state":"unavailable"}
	var values:Array=[]
	values.resize(inventory[part].size())
	values.fill(0.)
	values[0]=.04*intensity
	var result:=jog({part:values})
	if result.is_empty():return {"state":"unavailable"}
	if result.get("intervened",true):return {"state":"guarded"}
	return {"state":"measured","rotation_delta":result.joint_rotation_delta.get(part,[])}

func jog(offsets:Dictionary)->Dictionary:
	finish_probe()
	if offsets.is_empty() or not surface_ready:return {}
	var inventory:=joint_inventory()
	var channels:Array=[]
	var values:Array=[]
	for part in offsets:
		if not inventory.has(part) or not offsets[part] is Array:return {}
		var axes:Array=inventory[part]
		if offsets[part].size()!=axes.size():return {}
		for i in axes.size():
			channels.append([part,axes[i]])
			values.append(offsets[part][i])
	var saved:Dictionary={}
	for part in offsets:
		var i:int=actor.indices[part]
		saved[i]=actor.rig.get_bone_pose_rotation(i)
	var measured:=_apply_channels(channels,values,1.)
	if measured.get("intervened",true)==false:jog_baseline=saved
	return measured

func explore(values:Variant,intensity:float)->Dictionary:
	finish_probe()
	if not (values is Array) or values.size()!=JOINTS.size() or not surface_ready:return {}
	probe_anchors={"left":point("leftToes"),"right":point("rightToes")}
	probe_rotations={}
	for k in supported_chain():
		var index:int=actor.indices.get(k,-1)
		if index<0:return {}
		probe_rotations[index]=actor.rig.get_bone_pose_rotation(index)
	return _apply_channels(JOINTS,values,intensity)

func _apply_channels(channels:Array,values:Array,intensity:float)->Dictionary:
	if not is_finite(intensity) or intensity<0. or intensity>1.:return {}
	var base:Dictionary={}
	var before:Array[Vector3]=[]
	for site in SITES:before.append(point(site))
	var support0:=sample_contact()
	if support0.is_empty() or support0["hip_support_margin_m"]==null:return {}
	for i in channels.size():
		var v:Variant=values[i]
		if not (v is float or v is int) or not is_finite(float(v)) or absf(float(v))>LIMIT:return {}
	for i in channels.size():
		var channel:Array=channels[i]
		var b:int=actor.indices[channel[0]]
		var old:Quaternion=actor.rig.get_bone_pose_rotation(b)
		if not base.has(b):base[b]=old
		actor.rig.set_bone_pose_rotation(b,old*Quaternion(channel[1],float(values[i])*intensity))
	actor.apply_constraints()
	var solve:=resolve_position(support_anchors_from_snapshot(support0,before))
	var correction:Vector3=solve.get("offset",Vector3.ZERO)
	if solve.get("supported",false) and clearance.is_valid():
		var start:Vector3=actor.avatar.global_position
		if not clearance.call(start,start+correction):solve["supported"]=false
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
		return {"intervened":true,"support":support1,"input_count":channels.size()}
	for i in SITES.size():
		var v:Vector3=actor.avatar.global_basis.inverse()*(point(SITES[i])-before[i])
		displacement.append_array([v.x,v.y,v.z])
	# Read the applied local rotation after rig constraints; never echo the inputs.
	# A quaternion represents the actual combined rotation of a multi-axis bone.
	var joint_delta:Dictionary={}
	for channel in channels:
		var key:String=channel[0]
		if joint_delta.has(key):continue
		var b:int=actor.indices[key]
		var q:Quaternion=(base[b].inverse()*actor.rig.get_bone_pose_rotation(b)).normalized()
		joint_delta[key]=[q.x,q.y,q.z,q.w]
	return {"intervened":false,"displacement_m":displacement,"support":support1,"input_count":channels.size(),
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


# Contact geometry for a locomotion objective, independent of motor commands.
# An ankle, toe pivot and toe tip must all clear the floor to report release.
# These are neutral-calibrated geometric probes, not sole pressure sensors.
func step_probe(origins:Dictionary, start:Vector3, frame:Basis, elapsed:float)->Dictionary:
	var hips:=frame.inverse()*(point("hips")-start)
	var row:Dictionary={"t":elapsed,"hip":[hips.x,hips.y,hips.z]}
	for side in ["left","right"]:
		var toe:String=side+"Toes"
		var ankle:String=side+"Foot"
		if not actor.indices.has(toe) or not actor.indices.has(ankle):return {}
		var toe_index:int=actor.indices[toe]
		var tip:Variant=toe_tip(toe,toe_index)
		if not tip is Vector3:return {}
		var sites:Array[Vector3]=[point(ankle), point(toe), landmark(toe_index,tip)]
		var gaps:Array[float]=[]
		for j in sites.size():
			var floor:=floor_below(sites[j])
			if floor.is_empty():return {}
			var key:="%s%d"%[side,j]
			var distance:float=sites[j].y-float(floor.position.y)
			if not origins.has(key):origins[key]=distance
			gaps.append(distance-float(origins[key]))
		var pos:=frame.inverse()*(sites[0]-start)
		var toe_pos:=frame.inverse()*(sites[1]-start)
		row[side]={"gaps":gaps,"ankle":[pos.x,pos.y,pos.z],"toe":[toe_pos.x,toe_pos.y,toe_pos.z]}
	return row

## Calibrates two measured landmarks together. Targets are physical endpoints,
## not a stored posture, a route, a behavior choice, or evidence of a grasp.
func jog_finger_pair(pads:Node3D, destinations:Dictionary, boxes:Array=[])->Dictionary:
	finish_probe()
	if not surface_ready or not is_instance_valid(pads) or pads.stage!=actor or pads.side not in ["left","right"]:
		return {"state":"unavailable"}
	var points:Dictionary=pads.positions()
	if points.size()!=2:return {"state":"unavailable"}
	var arm_before:=ArmClearance.sample(actor,pads.side)
	var fingers:=["thumb","index"]
	var residuals:Array[Vector3]=[]
	var before:=0.
	for digit in fingers:
		var goal:Variant=destinations.get(digit)
		if not goal is Vector3 or not goal.is_finite():return {"state":"unavailable"}
		var delta:Vector3=goal-points[digit]
		before+=delta.length_squared()
		residuals.append(delta.limit_length(.018))
	var channels:Array=[]
	var columns:Array=[]
	var inv:=joint_inventory()
	for key in inv:
		if not str(key).begins_with(pads.side):continue
		var index:int=actor.indices[key]
		var roots:=[int(actor.indices.get(pads.side+"ThumbDistal",-1)),int(actor.indices.get(pads.side+"IndexDistal",-1))]
		var affects:=[false,false]
		for k in 2:
			var cursor:int=roots[k]
			while cursor>=0:
				if cursor==index:
					affects[k]=true
					break
				cursor=actor.rig.get_bone_parent(cursor)
		if not affects[0] and not affects[1]:continue
		# Sample the actual rig response, including finger proxy offsets and
		# the rig's coupled constraints; rotating a distal bone alone need
		# not move the tip proxy.
		for component in inv[key].size():
			var axis_probe:Array=[]
			axis_probe.resize(inv[key].size())
			axis_probe.fill(0.)
			axis_probe[component]=.016
			var sample:=jog({key:axis_probe})
			var plus:Dictionary=pads.positions()
			finish_probe()
			axis_probe[component]=-.016
			var other:=jog({key:axis_probe})
			var minus:Dictionary=pads.positions()
			finish_probe()
			var gradient:Array[Vector3]=[Vector3.ZERO,Vector3.ZERO]
			for k in 2:
				var digit:String=fingers[k]
				if plus.size()==2 and minus.size()==2 and not sample.get("intervened",true) and not other.get("intervened",true):
					gradient[k]=(plus[digit]-minus[digit])/.032
			channels.append(key)
			columns.append(gradient)
	if columns.is_empty():return {"state":"unavailable"}
	var values:Array[float]=[]
	values.resize(columns.size())
	values.fill(0.)
	var r0:=residuals[0]
	var r1:=residuals[1]
	var damping:=.00006
	for _pass in 100:
		for j in columns.size():
			var c0:Vector3=columns[j][0]
			var c1:Vector3=columns[j][1]
			var gradient:=c0.dot(r0)+c1.dot(r1)-damping*values[j]
			var next:=clampf(values[j]+gradient/(c0.length_squared()+c1.length_squared()+damping),-LIMIT,LIMIT)
			var step:=next-values[j]
			values[j]=next
			r0-=c0*step
			r1-=c1*step
	var offsets:Dictionary={}
	for j in channels.size():
		var key:String=channels[j]
		if not offsets.has(key):offsets[key]=[]
		offsets[key].append(values[j])
	var motion:=jog(offsets)
	if motion.get("intervened",true):return {"state":"guarded"}
	if ArmClearance.crossed(arm_before,ArmClearance.sample(actor,pads.side),boxes):
		finish_probe()
		return {"state":"guarded","guard_reason":"arm_clearance"}
	var applied:Dictionary=pads.positions()
	if applied.size()!=2:
		finish_probe()
		return {"state":"unavailable"}
	var after:=0.
	var report:Dictionary={}
	for digit in fingers:
		var a:Vector3=points[digit]
		var b:Vector3=applied[digit]
		var goal:Vector3=destinations[digit]
		for node in boxes:
			if not node is MeshInstance3D or not node.mesh is BoxMesh or not node.is_visible_in_tree():continue
			if HandSurface.surface_sample(node,a).is_empty() or HandSurface.crosses_box(node,a,b):
				finish_probe()
				return {"state":"guarded"}
		var remaining:=b.distance_to(goal)
		if remaining>a.distance_to(goal)+.0001:
			finish_probe()
			return {"state":"no_progress"}
		after+=remaining*remaining
		report[digit]={"before_m":a.distance_to(goal),"after_m":remaining}
	if after>=before-.000000001:
		finish_probe()
		return {"state":"no_progress"}
	return {"state":"measured","endpoints":report,"rotation_delta":motion.joint_rotation_delta}
