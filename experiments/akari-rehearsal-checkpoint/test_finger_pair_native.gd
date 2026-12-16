extends SceneTree
const Stage=preload("res://live_stage.gd")
const Whole=preload("res://nerva/whole_support.gd")
const Clearance=preload("res://nerva/arm_clearance.gd")
const Pads=preload("res://nerva/finger_contact_pads.gd")

class RigStage extends Stage:
	func _ready()->void:
		set_process(false)

func _initialize()->void:
	call_deferred("run")

func run()->void:
	var stage:=RigStage.new()
	root.add_child(stage)
	if not stage.load_body() or not stage.load_constraints():
		quit(2)
		return
	stage.relax_arm("leftUpperArm","leftLowerArm")
	stage.relax_arm("rightUpperArm","rightLowerArm")
	for key in stage.indices:
		stage.neutral[key]=stage.rig.get_bone_pose_rotation(stage.indices[key])
	stage.apply_constraints()
	var controller:=Whole.new(stage)
	controller.add_level_floor()
	await physics_frame
	await physics_frame
	controller.sample_contact()
	for side in ["left","right"]:
		var pads:=Pads.new(stage,side,262144)
		root.add_child(pads)
		var initial:=pads.positions()
		# Derive feasible endpoints from separate calibrated joint offsets
		# solely as a test oracle. The solver receives no offsets or pose.
		var source:=controller.jog({side+"UpperArm":[.029],side+"LowerArm":[-.016],
			side+"Hand":[.019],side+"IndexIntermediate":[.024],side+"ThumbProximal":[-.019]})
		if source.get("intervened",true):
			quit(8)
			return
		var desired:=pads.positions()
		controller.finish_probe()
		var outcome:=controller.jog_finger_pair(pads,desired)
		print("PAIR ",side," ",outcome)
		if outcome.get("state")!="measured":
			quit(3)
			return
		for end in outcome.endpoints.values():
			if float(end.after_m)>=float(end.before_m)-.001:
				quit(4)
				return
		var moved:=pads.positions()
		controller.finish_probe()
		var shield:=MeshInstance3D.new()
		var mesh:=BoxMesh.new()
		mesh.size=Vector3(.001,.001,.001)
		shield.mesh=mesh
		root.add_child(shield)
		shield.global_position=(initial.index+moved.index)*.5
		if controller.jog_finger_pair(pads,desired,[shield]).get("state")!="guarded":
			quit(5)
			return
		var after:=pads.positions()
		for digit in initial:
			if initial[digit].distance_to(after[digit])>.0001:
				quit(6)
				return
		shield.free()
		# Block only the forearm; both finger paths have ample clearance.
		var arm:=Clearance.sample(stage,side)
		var elbow_middle:Vector3=(arm[1]+arm[2])*.5
		var barrier:=AABB(elbow_middle-Vector3.ONE*.002,Vector3.ONE*.004)
		for item in initial.values():
			if barrier.grow(.020).has_point(item):
				quit(9)
				return
		var denied:=controller.jog_finger_pair(pads,desired,[barrier])
		var unchanged:=pads.positions()
		if denied.get("guard_reason")!="arm_clearance" or not unchanged.index.is_equal_approx(initial.index) or not unchanged.thumb.is_equal_approx(initial.thumb):
			quit(10)
			return
		print("ARM_SWEEP_BLOCKED ",side," no committed fingertip displacement")
		pads.free()
	print("FINGER_PAIR_NATIVE_OK")
	quit()
