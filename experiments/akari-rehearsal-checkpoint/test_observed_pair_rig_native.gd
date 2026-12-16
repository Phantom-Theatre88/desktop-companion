extends SceneTree
const Stage=preload("res://live_stage.gd")
const Whole=preload("res://nerva/whole_support.gd")
const Targets=preload("res://nerva/observed_finger_targets.gd")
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
		var span:Vector3=desired.index-desired.thumb
		if span.length()<=.018:
			quit(9)
			return
		var target:=StaticBody3D.new()
		target.collision_layer=2
		var fixture:=BoxShape3D.new()
		fixture.size=Vector3(span.length()-.014,.020,.020)
		var shape:=CollisionShape3D.new()
		shape.shape=fixture
		target.add_child(shape)
		root.add_child(target)
		var x:=span.normalized()
		var y:=Vector3.UP.slide(x).normalized()
		if y.length_squared()<.9:y=Vector3.BACK.slide(x).normalized()
		target.global_basis=Basis(x,y,x.cross(y)).orthonormalized()
		target.global_position=(desired.index+desired.thumb)*.5
		var marker:=MeshInstance3D.new()
		var outline:=BoxMesh.new()
		outline.size=fixture.size
		marker.mesh=outline
		target.add_child(marker)
		await physics_frame
		await physics_frame
		var observed:Array=[]
		for sign_value in [-1.,1.]:
			var q:=PhysicsRayQueryParameters3D.create(target.global_position+x*.10*sign_value,target.global_position,2)
			var hit:=target.get_world_3d().direct_space_state.intersect_ray(q)
			var face:=Targets.measured_face(hit,target)
			if face.is_empty():
				quit(10)
				return
			observed.append(face)
		if Targets.jog_observed_pair(controller,pads,marker,target,[observed[0]]).get("state")!="opposing_faces_not_available":
			quit(11)
			return
		var result:=Targets.jog_observed_pair(controller,pads,marker,target,observed)
		print("OBSERVED PAIR ",side," ",result.get("state")," ",result.get("endpoints"))
		if result.get("state")!="measured":
			quit(12)
			return
		for endpoint in result.endpoints.values():
			if float(endpoint.after_m)>=.002 or float(endpoint.after_m)>=float(endpoint.before_m):
				quit(13)
				return
		controller.finish_probe()
		var invalid:=observed.duplicate(true)
		invalid[1]["observed_ms"]-=2000
		if Targets.jog_observed_pair(controller,pads,marker,target,invalid).get("state")!="opposing_faces_not_available":
			quit(15)
			return
		target.global_position.y+=.003
		if Targets.jog_observed_pair(controller,pads,marker,target,observed).get("state")!="opposing_faces_not_available":
			quit(16)
			return
		target.global_position.y-=.003
		# A different collider between the perspective and the target must
		# not supply the missing face, even if it has a matching normal.
		var blocker:=StaticBody3D.new()
		blocker.collision_layer=2
		var obstruction:=CollisionShape3D.new()
		var obstruct_shape:=BoxShape3D.new()
		obstruct_shape.size=Vector3(.002,.03,.03)
		obstruction.shape=obstruct_shape
		blocker.add_child(obstruction)
		root.add_child(blocker)
		blocker.global_basis=target.global_basis
		blocker.global_position=target.global_position+x*.067
		await physics_frame
		await physics_frame
		var query:=PhysicsRayQueryParameters3D.create(target.global_position+x*.10,target.global_position,2)
		var blocked_hit:=target.get_world_3d().direct_space_state.intersect_ray(query)
		if blocked_hit.get("rid")!=blocker.get_rid() or not Targets.measured_face(blocked_hit,target).is_empty():
			quit(14)
			return
		blocker.free()
		target.free()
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
		pads.free()
	print("OBSERVED_PAIR_RIG_NATIVE_OK")
	quit()
