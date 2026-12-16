extends SceneTree
const Targets=preload("res://nerva/observed_finger_targets.gd")
func _initialize()->void:
	call_deferred("run")

func run()->void:
	var box:=MeshInstance3D.new()
	var mesh:=BoxMesh.new()
	mesh.size=Vector3(.02,.06,.08)
	box.mesh=mesh
	root.add_child(box)
	box.rotation.y=.39
	box.position=Vector3(.18,.9,.11)
	var a:={"position":box.to_global(Vector3(-.01,.005,-.003)),"normal":-box.global_basis.x}
	var b:={"position":box.to_global(Vector3(.01,.005,-.003)),"normal":box.global_basis.x}
	var fingers:={"thumb":box.to_global(Vector3(-.021,.006,-.003)),"index":box.to_global(Vector3(.024,.007,-.003))}
	var p:=Targets.sites_for_box(box,fingers,[a,b])
	if p.size()!=2 or absf(box.to_local(p.thumb).x+.017)>.00001 or absf(box.to_local(p.index).x-.017)>.00001:
		push_error("paired geometry")
		quit(2)
		return
	for bad in [[],[a],[a,a],[a,{"position":b.position-b.normal*.006,"normal":b.normal}],
		[a,{"position":box.to_global(Vector3(.01,.029,-.003)),"normal":b.normal}]]:
		if not Targets.sites_for_box(box,fingers,bad).is_empty():
			push_error("unobserved/invalid faces accepted")
			quit(3)
			return
	var swapped:=Targets.sites_for_box(box,{"thumb":fingers.index,"index":fingers.thumb},[a,b])
	if swapped.size()!=2 or not swapped.thumb.is_equal_approx(p.index):
		quit(4)
		return
	if not Targets.sites_for_box(box,{"thumb":box.global_position,"index":fingers.index},[a,b]).is_empty():
		quit(5)
		return
	box.hide()
	if not Targets.sites_for_box(box,fingers,[a,b]).is_empty():
		quit(6)
		return
	print("OBSERVED_FINGER_TARGETS_NATIVE_OK")
	quit()
