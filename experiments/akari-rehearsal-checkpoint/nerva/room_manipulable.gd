extends RefCounted
## Scene-authoring adapter. It adds an actual physical prop, not the
## intention to touch it, a grip, a path, or knowledge of its use.
const Sensor=preload("res://nerva/object_contact_sensor.gd")
const SUPPORT_LAYER:=1048576
const PAD_LAYER:=262144
const PROP_LAYER:=2097152

static func collider_for(owner:CollisionObject3D,size:Vector3)->void:
	var collision:=CollisionShape3D.new()
	var geometry:=BoxShape3D.new()
	geometry.size=size
	collision.shape=geometry
	owner.add_child(collision)

static func place_on(scene:Node3D,fixture:MeshInstance3D,id:String,size:Vector3,mass:float,offset:Vector2)->Dictionary:
	if (not is_instance_valid(fixture) or fixture.mesh==null or not fixture.is_visible_in_tree()
			or fixture.get_world_3d()!=scene.get_world_3d() or id.is_empty() or id.length()>80
			or not size.is_finite() or not offset.is_finite() or not is_finite(mass)
			or minf(size.x,minf(size.y,size.z))<.006 or maxf(size.x,maxf(size.y,size.z))>.30
			or mass<.005 or mass>1.):
		return {}
	var bounds:=fixture.global_transform*fixture.get_aabb()
	if not bounds.is_finite() or bounds.size.x<.2 or bounds.size.z<.15 or bounds.size.y<=0.:return {}
	var plan:=Vector2(bounds.get_center().x,bounds.get_center().z)+offset
	var p:=Vector3(plan.x,bounds.end.y+size.y*.5+.003,plan.y)
	if (p.x-size.x*.5<bounds.position.x or p.x+size.x*.5>bounds.end.x
			or p.z-size.z*.5<bounds.position.z or p.z+size.z*.5>bounds.end.z):
		return {}
	var base:=StaticBody3D.new()
	base.collision_layer=SUPPORT_LAYER
	base.collision_mask=0
	collider_for(base,bounds.size)
	scene.add_child(base)
	base.global_position=bounds.get_center()
	var prop:=Sensor.new()
	prop.set_meta("observed_id",id)
	prop.mass=mass
	prop.collision_layer=PROP_LAYER
	prop.collision_mask=SUPPORT_LAYER|PAD_LAYER|PROP_LAYER
	prop.continuous_cd=true
	collider_for(prop,size)
	var mark:=MeshInstance3D.new()
	var mesh:=BoxMesh.new()
	mesh.size=size
	var material:=StandardMaterial3D.new()
	material.albedo_color=Color("#728698")
	mesh.material=material
	mark.mesh=mesh
	prop.add_child(mark)
	scene.add_child(prop)
	prop.global_position=p
	return {"prop":prop,"marker":mark,"support":base,"bounds":bounds}
