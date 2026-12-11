extends RefCounted
# A semantic approach is translated into geometry and observed on the VRM.
# Use the existing full-body controller only for the travel segment.
const GaitControl=preload("res://nerva/locomotion-candidate/controller.gd")
const Solver=preload("res://nerva/locomotion-candidate/leg_solver.gd")
const STANDOFF:=0.58
var stage:Node3D
var driver:RefCounted
var solver:RefCounted
var base_z:=0.
var started_z:=0.
var wanted_z:=0.
var unavailable:=false
var interrupted:=false
var last:Dictionary={}
var max_contact:=0.
var elapsed:=0.
var moving:=false
var speed_scale:=.38
var stride_limit:=.19
var step_period:=.48
var body_carry:=1.
var brake_curve:=.69
var toe_hinge_enabled:=true
var landing_blend:=true
var jointed_arms:=false
var open_stride:=false
var torso_counter:=false
var final_ankle_roll:=0.

func _init(s:Node3D)->void:
	stage=s

func detail_at(target:Vector3)->bool:
	return target.z-body_position().z<=STANDOFF+.035

func body_position()->Vector3:
	return stage.rig.to_global(stage.p("hips"))

func begin(target:Vector3, enabled:bool)->void:
	begin_travel(target.z-STANDOFF,enabled,"")

func begin_travel(destination:float, enabled:bool, first_foot:String)->void:
	started_z=body_position().z
	wanted_z=destination
	base_z=stage.avatar.position.z
	unavailable=not enabled
	interrupted=false
	elapsed=0.
	final_ankle_roll=0.
	max_contact=0.
	last={}
	driver=null
	moving=false
	if unavailable:return
	# Capture neutral contact geometry, not a previous take's pivot/weight shift.
	var rig:Skeleton3D=stage.rig
	var i:int=stage.indices["hips"]
	var previous:=rig.get_bone_pose_position(i)
	var stored:Dictionary={}
	rig.set_bone_pose_position(i,stage.motor.hip_rest)
	for key in stage.neutral:
		var idx:int=stage.indices[key]
		stored[idx]=rig.get_bone_pose_rotation(idx)
		rig.set_bone_pose_rotation(idx,stage.neutral[key])
	solver=Solver.new(stage)
	driver=GaitControl.new(stage,solver)
	driver.speed=speed_scale
	driver.stride_limit=stride_limit
	driver.step_period=step_period
	driver.body_carry=body_carry
	driver.brake_curve=brake_curve
	driver.toe_hinge_enabled=toe_hinge_enabled
	driver.landing_blend=landing_blend and first_foot==""
	driver.jointed_arms=jointed_arms and first_foot==""
	driver.open_stride=open_stride and first_foot==""
	driver.torso_counter=torso_counter and first_foot==""
	for idx in stored:rig.set_bone_pose_rotation(idx,stored[idx])
	rig.set_bone_pose_position(i,previous)
	if first_foot!="":
		driver.previous_side="right" if first_foot=="left" else "left"
		driver.speed=.55
	driver.walk_to(clampf(wanted_z-base_z,-.45,.86))
	moving=true

func update(dt:float, permitted:bool, clear:bool)->void:
	if not moving:return
	elapsed+=dt
	if not permitted:unavailable=true
	if not clear:interrupted=true
	if (unavailable or interrupted or elapsed>4.3) and driver.moving_side=="":
		driver.walk_to(float(driver.travel))
	solver.clock+=dt
	last=driver.update(dt)
	max_contact=maxf(max_contact,float(last.support_error_m))
	if driver.stationary() and driver.foot_roll_settled() or elapsed>6.0:
		for side in ["left","right"]:
			final_ankle_roll=maxf(final_ankle_roll,absf(float(solver.feet[side].get("toe_pitch",0.))))
		stage.avatar.position.z=base_z+float(driver.travel)
		moving=false

func finish(target:Vector3)->Dictionary:
	var settled:bool=driver!=null and not moving and driver.stationary()
	var actual:=body_position()
	var visible:=detail_at(target)
	var steps:=int(last.get("step_count",0))
	var advance:=actual.z-started_z
	var result:="approached" if settled and visible and steps>0 and advance>.035 else "not_reached"
	if unavailable:result="body_unavailable"
	elif interrupted:result="path_interrupted"
	return {"result":result,"settled":settled,"detail_visible":visible and not interrupted,
		"body_xyz":[actual.x,actual.y,actual.z],"distance_advanced_m":advance,
		"footfalls":steps,"handoff_roll_deg":rad_to_deg(final_ankle_roll),"desired_z":wanted_z,"support_error_m":max_contact,
		"travel_time_s":elapsed,"speed_m_s":speed_scale,"stride_m":stride_limit,"step_period_s":step_period}
