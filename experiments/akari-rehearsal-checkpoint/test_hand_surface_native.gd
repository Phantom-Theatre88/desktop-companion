
extends SceneTree
const HandContact=preload("res://nerva/hand_contact.gd")
func _initialize()->void:
	var m:=MeshInstance3D.new()
	m.mesh=BoxMesh.new()
	m.mesh.size=Vector3(.20,.10,.10)
	root.add_child.call_deferred(m)
	call_deferred("measure",m)
func measure(m:MeshInstance3D)->void:
	m.position=Vector3(1.,2.,3.)
	m.rotation.y=.36
	var outside=HandContact.surface_sample(m,m.to_global(Vector3(.12,0.,0.)))
	var surface=HandContact.surface_sample(m,m.to_global(Vector3(.10,0.,0.)))
	var inside=HandContact.surface_sample(m,m.to_global(Vector3(.07,0.,0.)))
	assert(outside.state=="separated" and absf(outside.gap_m-.02)<.0002)
	assert(surface.state=="surface_proxy" and absf(surface.gap_m)<.0002)
	assert(inside.state=="penetrating" and absf(inside.gap_m+.03)<.0002)
	m.scale.x=1.25
	assert(HandContact.surface_sample(m,m.global_position).is_empty())
	print("Godot oriented box surface evidence: passed")
	quit()

