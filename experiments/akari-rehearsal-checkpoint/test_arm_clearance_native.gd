extends SceneTree
const Sweep=preload("res://nerva/arm_clearance.gd")

func _initialize()->void:
	call_deferred("run")

func run()->void:
	var a:=[Vector3(-.16,1.,0.),Vector3(-.16,1.,.24),Vector3(-.16,1.,.46),Vector3(-.16,1.,.53)]
	var b:=[Vector3(.16,1.,0.),Vector3(.16,1.,.24),Vector3(.16,1.,.46),Vector3(.16,1.,.53)]
	var edge:=AABB(Vector3(-.0005,.98,.28),Vector3(.001,.04,.025))
	if Sweep.crossed(a,a,[edge]) or Sweep.crossed(b,b,[edge]) or not Sweep.crossed(a,b,[edge]):
		quit(2)
		return
	var remote:=edge
	remote.position.y+=.30
	if Sweep.crossed(a,b,[remote]) or not Sweep.crossed([],a,[edge]):
		quit(3)
		return
	# An optional private-room fixture reads original furniture geometry;
	# no model, textures, scene names or renderings are published by the test.
	if OS.get_cmdline_user_args().has("--room-copy"):
		var packed:=load("res://room/room.glb") as PackedScene
		if packed==null:
			quit(4)
			return
		var room:=packed.instantiate() as Node3D
		root.add_child(room)
		var selected:=0
		for node in room.find_children("*","MeshInstance3D",true,false):
			if not str(node.name).to_lower().begins_with("desk solid oak top"):continue
			var bounds:AABB=node.global_transform*node.get_aabb()
			var center:=bounds.get_center()
			var y:=bounds.end.y+.016
			var q:=[Vector3(bounds.position.x-.18,y,center.z),Vector3(bounds.position.x+.10,y,center.z),
				Vector3(bounds.end.x+.08,y,center.z),Vector3(bounds.end.x+.14,y,center.z)]
			var h:=[]
			for point in q:h.append(point+Vector3.UP*.3)
			if not Sweep.crossed(q,q,[bounds]) or Sweep.crossed(h,h,[bounds]):
				quit(5)
				return
			selected+=1
		if selected<1:
			quit(6)
			return
		print("ORIGINAL_ROOM_DESK_GUARD_OK meshes=",selected)
	print("ARM_SWEEP_NATIVE_OK")
	quit()
