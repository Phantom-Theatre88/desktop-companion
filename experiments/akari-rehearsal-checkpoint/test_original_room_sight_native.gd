extends SceneTree
const Adapter=preload("res://nerva/room_restore.gd")

func _initialize()->void:
	call_deferred("check_current_view")

func check_current_view()->void:
	var room:=Adapter.new()
	root.add_child(room)
	var panel:=MeshInstance3D.new()
	panel.mesh=BoxMesh.new()
	panel.mesh.size=Vector3(.5,.5,.2)
	panel.position=Vector3(.4,0.,1.2)
	room.add_child(panel)
	room.selected.append(panel)
	var camera:=Vector3.ZERO
	var facing:=panel.position.normalized()
	var first:=room.see(camera,facing).get("surface-1",{}) as Dictionary
	if first.is_empty() or not is_equal_approx(first.position.z,1.10) or first.has("bounds"):
		push_error("Did not report the near observed point, or leaked whole dimensions")
		quit(1)
		return
	if room.see(camera,Vector3.UP).has("surface-1"):
		push_error("Cached the old sighting after the measured view changed")
		quit(1)
		return
	room.occluders.append(AABB(Vector3(-.2,-.2,.45),Vector3(.7,.4,.2)))
	if room.see(camera,facing).has("surface-1"):
		push_error("Reported an occluded panel")
		quit(1)
		return
	print("ROOM_CURRENT_HEAD_VIEW_PASS")
	quit()
