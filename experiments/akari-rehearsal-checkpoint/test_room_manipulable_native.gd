extends SceneTree
const World=preload("res://nerva/world.gd")
const Adapter=preload("res://nerva/room_manipulable.gd")

class SceneFixture extends World:
	func _ready()->void:
		set_process(false)

func _initialize()->void:
	call_deferred("run")

func fail(code:int)->void:
	printerr("ROOM_MANIPULABLE_FAIL ",code)
	quit(code)

func ticks(n:int)->void:
	for i in n:await physics_frame

func run()->void:
	var stage:=SceneFixture.new()
	root.add_child(stage)
	if not stage.load_body() or not stage.load_constraints():
		fail(2)
		return
	stage.autonomous_layout=true
	var table:MeshInstance3D
	if OS.get_cmdline_user_args().has("--room-copy"):
		var packed:=load("res://room/room.glb") as PackedScene
		if packed==null:
			fail(3)
			return
		var room:=packed.instantiate() as Node3D
		stage.add_child(room)
		for item in room.find_children("*","MeshInstance3D",true,false):
			if str(item.name).to_lower().begins_with("desk solid oak top"):
				table=item
				break
	else:
		table=MeshInstance3D.new()
		var rect:=BoxMesh.new()
		rect.size=Vector3(.70,.045,.52)
		table.mesh=rect
		table.position=Vector3(0.,.78,-.2)
		stage.add_child(table)
	if not is_instance_valid(table):
		fail(4)
		return
	var visual:=MeshInstance3D.new()
	visual.mesh=BoxMesh.new()
	stage.add_child(visual)
	stage.object_markers["visual-only"]=visual
	var bounds:=table.global_transform*table.get_aabb()
	var size:=Vector3(.065,.040,.043)
	if stage.register_room_prop(table,"visual-only",size,.040) or not stage.register_room_prop(table,"shape-A",size,.040):
		fail(5)
		return
	if stage.register_room_prop(table,"shape-A",size,.040) or stage.register_room_prop(table,"out-of-support",size,.040,Vector2(100.,0.)):
		fail(6)
		return
	var prop:RigidBody3D=stage.physical_room_props["shape-A"]
	var mark:MeshInstance3D=stage.object_markers["shape-A"]
	var ray_body:StaticBody3D=stage.eye_surfaces["shape-A"]
	stage.setup_eye_surfaces()
	for pads in stage.local_finger_pads.values():
		if pads.is_physics_processing():
			fail(7)
			return
	await ticks(38)
	var settled:=prop.global_position
	if absf(settled.y-(bounds.end.y+size.y*.5))>.007 or prop.freeze or prop.gravity_scale<.9:
		fail(8)
		return
	var at:=Vector3(settled.x,.015,settled.z-.79)
	stage.avatar.global_position=at
	stage.avatar.rotation.y=0.
	await ticks(3)
	stage.track_room_props()
	if not stage.object_is_visible("shape-A"):
		fail(9)
		return
	stage.avatar.rotation.y=PI
	if stage.object_is_visible("shape-A"):
		fail(10)
		return
	stage.avatar.rotation.y=0.
	# A small test disturbance, not an AKARI motion or an authored route.
	prop.apply_central_impulse(Vector3(.021,0.,0.))
	await ticks(18)
	stage.track_room_props()
	var shifted:=prop.global_position
	print("PROP_DELTA ",shifted-settled," mesh ",mark.global_position-shifted," eye ",ray_body.global_position-shifted)
	if shifted.distance_to(settled)<.008 or not mark.global_position.is_equal_approx(shifted) or not ray_body.global_position.is_equal_approx(shifted):
		fail(11)
		return
	if not shifted.is_equal_approx(stage.objects["shape-A"]) or not stage.hand_guard_geometry().has(bounds):
		fail(12)
		return
	print("ROOM_PROP_PHYSICS_OK displacement_m=",shifted.distance_to(settled)," desk_support=",bounds.size.y)
	prop.queue_free()
	await ticks(3)
	stage.track_room_props()
	if stage.objects.has("shape-A") or stage.eye_surfaces.has("shape-A") or not is_instance_valid(visual):
		fail(13)
		return
	quit()
