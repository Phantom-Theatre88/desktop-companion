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

func begin(a:float,d:float)->void:
	origin=stage.avatar.position
	starting_yaw=stage.avatar.rotation.y
	turn=clampf(a,-PI*.5,PI*.5)
	stride=clampf(d,.0,.35)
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
	var measured:Dictionary=driver.update(dt)
	maximum_support=maxf(maximum_support,float(measured.support_error_m))
	if phase==1 and driver.turned():
		# Transfer the actually completed pivot to the character transform.
		stage.avatar.rotation.y=wrapf(starting_yaw+turn,-PI,PI)
		rig_controller()
		var safe:float=clearance.call(origin,direction,stride)
		blocked=safe<stride-.005
		if safe<.025:
			finish()
			return
		driver.walk_to(safe)
		phase=2
	elif phase==2:
		moved=float(driver.travel)
		if driver.stationary() and driver.foot_roll_settled():
			stage.avatar.position=origin+direction*moved
			finish()

func finish()->void:
	phase=0
	result={"result":"blocked" if blocked else "stepped","distance":moved,
		"translation":[stage.avatar.position.x-origin.x,stage.avatar.position.z-origin.z],
		"heading":stage.avatar.rotation.y,"footfalls":driver.cycles,"support_error_m":maximum_support}

