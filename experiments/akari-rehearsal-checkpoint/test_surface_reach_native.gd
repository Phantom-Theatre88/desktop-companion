extends SceneTree
const Stage=preload("res://live_stage.gd")
const Whole=preload("res://nerva/whole_support.gd")
const Surface=preload("res://nerva/hand_contact.gd")

class RigStage extends Stage:
	func _ready()->void:
		set_process(false)

func _initialize()->void:
	call_deferred("run")

func box(size:Vector3,center:Vector3)->MeshInstance3D:
	var mesh:=BoxMesh.new()
	mesh.size=size
	var marker:=MeshInstance3D.new()
	marker.mesh=mesh
	root.add_child(marker)
	marker.global_position=center
	return marker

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
		var tip:Vector3=Surface.fingertip(stage,side)
		var target:=box(Vector3(.10,.10,.06),tip+Vector3(0,0,.049))
		var result:=controller.approach_hand_surface(side,"target",target,1.)
		print("REACH ",side," ",result)
		if result.get("state")!="near_surface" or not float(result.gap_after_m)>=0. or float(result.gap_after_m)>=float(result.gap_before_m):
			quit(3)
			return
		controller.finish_probe()
		var shield:=box(Vector3(.12,.12,.001),tip+Vector3(0,0,.008))
		result=controller.approach_hand_surface(side,"target",target,1.,[shield])
		print("THIN_BLOCKER ",side," ",result)
		var safe_tip:Vector3=Surface.fingertip(stage,side)
		if result.get("state")!="guarded" or safe_tip.distance_to(tip)>.0001:
			quit(4)
			return
		shield.hide()
		target.position.z+=.30
		result=controller.approach_hand_surface(side,"target",target,1.)
		if result.get("state")=="near_surface":
			quit(5)
			return
		controller.finish_probe()
		target.hide()
		if controller.approach_hand_surface(side,"target",target,1.).get("state")!="unavailable":
			quit(6)
			return
		target.queue_free()
		shield.queue_free()
	print("SURFACE_REACH_NATIVE_OK")
	quit()
