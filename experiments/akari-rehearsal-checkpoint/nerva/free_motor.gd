extends RefCounted
## Executes just one bounded stride; no destination or route selection.
const Gait=preload("res://nerva/locomotion-candidate/controller.gd")
const Solver=preload("res://nerva/locomotion-candidate/leg_solver.gd")
var stage:Node3D
var driver:RefCounted
var solver:RefCounted
var origin:Vector3
var starting_yaw:=0.
var direction:=Vector3.BACK
var stride:=0.
var turn:=0.
var phase:=0
var blocked:=false
var live_guard:=false
var leg_limit:=0.
var braking:=false
var moved:=0.
var maximum_support:=0.
var result:Dictionary={}

func _init(s:Node3D)->void:
	stage=s

func rig_controller()->void:
	for key in stage.neutral:
		stage.rig.set_bone_pose_rotation(stage.indices[key],stage.neutral[key])
	stage.rig.set_bone_pose_position(stage.indices["hips"],stage.motor.hip_rest)
	solver=Solver.new(stage)
	driver=Gait.new(stage,solver)
	driver.landing_blend=true
	driver.jointed_arms=true
	driver.torso_counter=true
	driver.speed=.36
	driver.stride_limit=.19

func begin(a:float,d:float,guard:=false)->void:
	live_guard=guard
	braking=false
	origin=stage.avatar.position
	starting_yaw=stage.avatar.rotation.y
	turn=clampf(a,-PI*.5,PI*.5)
	stride=clampf(d,-.15 if live_guard else .0,.35)
	direction=Basis(Vector3.UP,starting_yaw+turn)*Vector3.BACK
	result={}
	moved=0.
	maximum_support=0.
	blocked=false
	rig_controller()
	phase=1
	driver.turn_to(turn)

func update(dt:float,enabled:bool,clearance:Callable)->void:
	if phase==0:return
	if not enabled:
		phase=0
		result={"result":"body_unavailable"}
		return
	solver.clock+=dt
	if live_guard and phase==2 and not braking:
		var travel:float=driver.travel
		var now:=origin+direction*travel
		var outstanding:=absf(leg_limit-travel)
		if outstanding>.01 and clearance.call(now,direction*signf(stride),outstanding)<outstanding-.005:
			blocked=true
			braking=true
			driver.walk_to(travel)
	var measured:Dictionary=driver.update(dt)
	maximum_support=maxf(maximum_support,float(measured.support_error_m))
	if phase==1 and driver.turned():
		# Transfer the actually completed pivot to the character transform.
		stage.avatar.rotation.y=wrapf(starting_yaw+turn,-PI,PI)
		rig_controller()
		var distance:=absf(stride)
		var safe:float=clearance.call(origin,direction*signf(stride),distance)
		blocked=safe<distance-.005
		if safe<.025:
			finish()
			return
		leg_limit=safe*signf(stride)
		driver.walk_to(leg_limit)
		phase=2
	elif phase==2:
		moved=float(driver.travel)
		if driver.stationary() and driver.foot_roll_settled():
			stage.avatar.position=origin+direction*moved
			if live_guard:
				# Commit the already-rendered trunk translation to the scene root;
				# do not add it a second time via the pelvis on the receipt frame.
				stage.rig.set_bone_pose_position(stage.indices["hips"],stage.motor.hip_rest)
			finish()

func finish()->void:
	phase=0
	result={"result":"blocked" if blocked else ("turned" if live_guard and absf(stride)<.025 else "stepped"),"distance":absf(moved),
		"turn_deg":rad_to_deg(wrapf(stage.avatar.rotation.y-starting_yaw,-PI,PI)),
		"translation":[stage.avatar.position.x-origin.x,stage.avatar.position.z-origin.z],
		"heading":stage.avatar.rotation.y,"footfalls":driver.cycles,"support_error_m":maximum_support}

