extends SceneTree
## Step 0.1: measure NERVA's existing joint inputs on the real imported VRM.
## These isolated calibration pulses never feed Brain, Ghost, or motor learning.
const Stage=preload("res://live_stage.gd")
const Whole=preload("res://nerva/whole_support.gd")
const MAG:=.04
const TOL:=.002

class RigStage extends Stage:
	func _ready() -> void:
		set_process(false)

func _initialize() -> void:
	call_deferred("run")

func snapshot(stage:Node3D) -> Dictionary:
	var values:Dictionary={}
	for key in stage.indices:
		values[key]=stage.rig.get_bone_pose_rotation(stage.indices[key]).normalized()
	return values

func run() -> void:
	var stage:=RigStage.new()
	root.add_child(stage)
	if not stage.load_body() or not stage.load_constraints():
		printerr("Step 0.1: VRM or constraints failed to load")
		quit(2)
		return
	stage.relax_arm("leftUpperArm","leftLowerArm")
	stage.relax_arm("rightUpperArm","rightLowerArm")
	for key in stage.indices:
		stage.neutral[key]=stage.rig.get_bone_pose_rotation(stage.indices[key])
	stage.apply_constraints()
	var motor:=Whole.new(stage)
	motor.add_level_floor()
	await physics_frame
	await physics_frame
	if motor.sample_contact().get("stance_state",[]).size()!=10:
		printerr("Step 0.1: both floor references required")
		quit(3)
		return
	var baseline:=snapshot(stage)
	var original_root:Vector3=stage.avatar.global_position
	var count:=0
	var tests:Array=[]
	var inventory:=motor.joint_inventory()
	for part in inventory:
		for i in inventory[part].size():
			tests.append([part,i,inventory[part][i]])
	for test in tests:
		var part:String=test[0]
		var i:int=test[1]
		var axis:Vector3=test[2]
		var signs:Array=[]
		for sgn in [-1.,1.]:
			for key in baseline:
				stage.rig.set_bone_pose_rotation(stage.indices[key],baseline[key])
			stage.apply_constraints()
			var values:Array=[]
			values.resize(inventory[part].size())
			values.fill(0.)
			values[i]=sgn*MAG
			var before:=snapshot(stage)
			var receipt:=motor.jog({part:values})
			var after:=snapshot(stage)
			var relative:Quaternion=(before[part].inverse()*after[part]).normalized()
			var error:=relative.angle_to(Quaternion(axis,sgn*MAG))
			var measured:Array=receipt.get("joint_rotation_delta",{}).get(part,[])
			var readback_ok:bool=receipt.get("joint_rotation_delta",{}).size()==1 and measured.size()==4
			if readback_ok:
				var q:=Quaternion(float(measured[0]),float(measured[1]),float(measured[2]),float(measured[3]))
				readback_ok=absf(q.length()-1.)<.00001 and q.angle_to(relative)<TOL
			var leakage:=0.
			for key in before:
				if key!=part:
					leakage=maxf(leakage,before[key].angle_to(after[key]))
			var moved:=Vector3(relative.x,relative.y,relative.z).dot(axis)*signf(relative.w)
			motor.finish_probe()
			var restored:=snapshot(stage)
			var reversion:=0.
			for key in before:
				reversion=maxf(reversion,before[key].angle_to(restored[key]))
			var ok:bool=receipt.get("intervened",true)==false and readback_ok and error<TOL and leakage<TOL and reversion<TOL and moved*sgn>0. and stage.avatar.global_position.distance_to(original_root)<.0001
			signs.append({"requested_deg":rad_to_deg(sgn*MAG),"measured_deg":rad_to_deg(2.*asin(clampf(moved,-1.,1.))),"intervened":receipt.get("intervened"),"other_joint_max_deg":rad_to_deg(leakage),"pass":ok})
		if signs[0].pass and signs[1].pass:
			count+=1
		print(JSON.stringify({"part":part,"axis":str(axis),"trials":signs}))
	for key in baseline:
		stage.rig.set_bone_pose_rotation(stage.indices[key],baseline[key])
	stage.apply_constraints()
	# A rejected out-of-range input must not leave a pose or claim readback.
	var outside:Array=[]
	outside.resize(Whole.JOINTS.size())
	outside.fill(0.)
	outside[0]=Whole.LIMIT+.01
	var rejected:Dictionary=motor.explore(outside,1.)
	var safe_reject:bool=rejected.is_empty()
	var restored:=snapshot(stage)
	for part in baseline:
		safe_reject=safe_reject and baseline[part].angle_to(restored[part])<TOL
	var unknown:Dictionary=motor.jog({"missing":[MAG]})
	var jog_range:Dictionary=motor.jog({"leftHand":[Whole.LIMIT+.01]})
	safe_reject=safe_reject and unknown.is_empty() and jog_range.is_empty()
	print("OUT_OF_RANGE_REJECTED=",safe_reject)
	print("STEP_0_1 ",count,"/",tests.size()," axes; ",inventory.size()," parts; ",stage.indices.size()," mapped bones")
	quit(0 if count==55 and tests.size()==55 and inventory.size()==54 and baseline.size()==54 and safe_reject else 1)

