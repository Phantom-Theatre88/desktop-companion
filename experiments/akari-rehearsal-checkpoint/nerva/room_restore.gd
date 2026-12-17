extends Node3D
## Restored presentation and a narrow geometry-based sight adapter.
var room_loaded:=false
var sight_boxes:Dictionary={}
var occluders:Array[AABB]=[]
var selected:Array[MeshInstance3D]=[]

func restore(actor:Node3D)->bool:
	_load_room_geometry()
	if not room_loaded:return false
	_room_environment()
	actor.position=Vector3(0.,.03,-2.95)
	var room:Node3D=get_node("ImportedRoom")
	for child in room.find_children("*","MeshInstance3D",true,false):
		var mesh:MeshInstance3D=child
		var key:=str(mesh.name).to_lower()
		if not mesh.is_visible_in_tree():continue
		var bbox:=mesh.global_transform*mesh.get_aabb()
		if bbox.get_center().z < -4.55 or bbox.get_center().z>.15:continue
		if "glass" not in key and "curtain" not in key:
			occluders.append(bbox)
		if key.begins_with("desk solid oak top") or key.begins_with("low oak table top") or key.begins_with("bookshelf recessed back") or key.begins_with("single mattress upholstered core") or key.begins_with("rose floor pouf") or key.begins_with("windowsill"):
			selected.append(mesh)
	for child in find_children("Laptop display back*", "MeshInstance3D",true,false):
		selected.append(child)
	var object_ids:Dictionary={}
	for i in range(selected.size()):
		object_ids["surface-"+str(i+1)]=str(selected[i].name)
	var out:=FileAccess.open(OS.get_cmdline_user_args()[0].path_join("verified-room-meshes.json"),FileAccess.WRITE)
	if out:out.store_string(JSON.stringify(object_ids))
	return not selected.is_empty()

func see(eye:Vector3, forward:Vector3)->Dictionary:
	if forward.length_squared()<.99:return {}
	forward=forward.normalized()
	var result:Dictionary={}
	for i in range(selected.size()):
		var mesh:=selected[i]
		var box:=mesh.global_transform*mesh.get_aabb()
		var point:=box.get_center()
		var v:=point-eye
		var planar:=Vector2(v.x,v.z)
		if planar.length()>.03 and v.length()<=3.2 and v.normalized().dot(forward)>=cos(1.1):
			var surface:Variant=box.intersects_segment(eye,point)
			if not surface is Vector3:continue
			var nearest:=eye.distance_to(surface)
			var blocked:=false
			for b in occluders:
				if b==box:continue
				var hit:Variant=b.intersects_segment(eye,point)
				if hit is Vector3 and eye.distance_to(hit)<nearest-.055:
					blocked=true
					break
			if not blocked:
				result["surface-"+str(i+1)]={"position":surface}
	return result


func _load_room_geometry() -> void:
	var path := "res://room/room.glb"
	if not ResourceLoader.exists(path):
		push_warning("Room GLB missing. Character remains available; integration is not complete.")
		return
	var packed := load(path) as PackedScene
	if packed == null:
		push_error("Room GLB could not be loaded.")
		return
	var room := packed.instantiate() as Node3D
	if room == null:
		push_error("Room root is not Node3D.")
		return
	room.name = "ImportedRoom"
	add_child(room)
	_room_material_visibility(room)
	# Original Blender PBR is baked into room.glb; do not replace it with generated grain.
	_refine_transparent_fabric(room)
	# City is rebuilt as a separate layered scene.
	# Plant geometry is supplied by living_details_v10.
	load("res://scripts/interior_finish_v7.gd").new().apply(self, room)
	load("res://scripts/city_v8.gd").new().build(self, room)
	load("res://scripts/living_details_v10.gd").new().build(self, room)
	# GLB exporter transforms Blender Z-up to Godot Y-up in meters.
	room_loaded = true

func _room_environment() -> void:
	var world := WorldEnvironment.new()
	var environment := Environment.new()
	environment.background_mode = Environment.BG_SKY
	var sky_resource := Sky.new()
	var sky_material := ProceduralSkyMaterial.new()
	sky_material.sky_top_color = Color(0.34, 0.53, 0.78)
	sky_material.sky_horizon_color = Color(0.62, 0.73, 0.88)
	sky_material.ground_horizon_color = Color(0.62, 0.73, 0.88)
	sky_material.ground_bottom_color = Color(0.27, 0.29, 0.34)
	sky_material.sky_curve = 0.10
	sky_resource.sky_material = sky_material
	environment.sky = sky_resource
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color(1.0, 0.95, 0.88)
	environment.ambient_light_energy = 0.20
	environment.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	# Forward+ GI provides room bounce lighting without fixing WORLD to one time.
	environment.sdfgi_enabled = true
	environment.sdfgi_use_occlusion = true
	environment.sdfgi_read_sky_light = false
	environment.sdfgi_min_cell_size = 0.15
	environment.sdfgi_energy = 0.75
	environment.ssao_enabled = true
	environment.ssao_radius = 0.35
	environment.ssao_intensity = 1.1
	environment.ssao_power = 1.2
	world.environment = environment
	add_child(world)
	var reflection := ReflectionProbe.new()
	reflection.name = "RoomReflectionProbe"
	reflection.position = Vector3(0, 1.25, -2.10)
	reflection.size = Vector3(3.9, 2.5, 4.2)
	reflection.box_projection = true
	reflection.intensity = 0.35
	add_child(reflection)
	var ceiling_lamp := OmniLight3D.new()
	ceiling_lamp.position = Vector3(0, 2.12, -2.65)
	ceiling_lamp.light_color = Color(1.0, 0.72, 0.46)
	ceiling_lamp.light_energy = 0.25
	ceiling_lamp.shadow_enabled = true
	ceiling_lamp.shadow_bias = 0.04
	ceiling_lamp.shadow_opacity = 0.30
	ceiling_lamp.shadow_blur = 3.0
	ceiling_lamp.light_specular = 0.25
	ceiling_lamp.shadow_normal_bias = 0.4
	ceiling_lamp.omni_range = 5.5
	add_child(ceiling_lamp)
	var daylight := SpotLight3D.new()
	daylight.name = "SharedWindowDaylight"
	daylight.position = Vector3(0.0, 1.85, -4.12)
	daylight.light_color = Color(0.88, 0.93, 1.0)
	daylight.light_energy = 0.32
	daylight.spot_range = 7.0
	daylight.spot_angle = 75.0
	daylight.spot_attenuation = 0.55
	daylight.shadow_enabled = true
	daylight.shadow_bias = 0.04
	daylight.shadow_opacity = 0.25
	daylight.shadow_blur = 3.0
	daylight.light_specular = 0.20
	daylight.shadow_normal_bias = 0.4
	add_child(daylight)
	daylight.look_at(Vector3(0.0, 0.75, -1.2), Vector3.UP)
	# Modest shadow-free fill supports the face without adding another shadow pattern.
	var fill := OmniLight3D.new()
	fill.name = "SoftInteriorFill"
	fill.position = Vector3(0.0, 1.65, -0.35)
	fill.light_color = Color(1.0, 0.91, 0.82)
	fill.light_energy = 0.26
	fill.omni_range = 5.0
	fill.light_specular = 0.10
	fill.shadow_enabled = false
	add_child(fill)

func _room_material_visibility(node: Node) -> void:
	if node is MeshInstance3D:
		var mesh_node := node as MeshInstance3D
		if str(mesh_node.name).begins_with("Window full height") or str(mesh_node.name).begins_with("Sheer curtain"):
			mesh_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for child in node.get_children():
		_room_material_visibility(child)

# The original avatar GLB declares KHR_materials_unlit on every material.
# Duplicate only material instances so the original avatar file stays unchanged.

func _refine_transparent_fabric(node: Node) -> void:
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if str(mi.name).begins_with("Sheer curtain"):
			var material := StandardMaterial3D.new()
			material.albedo_color = Color(0.94, 0.91, 0.85, 0.22)
			material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			material.cull_mode = BaseMaterial3D.CULL_DISABLED
			material.roughness = 0.96
			material.backlight_enabled = true
			material.backlight = Color(0.40, 0.36, 0.30)
			mi.material_override = material
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
		elif str(mi.name).begins_with("Window full height"):
			var material := StandardMaterial3D.new()
			material.albedo_color = Color(0.91, 0.95, 1.0, 0.045)
			material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			material.roughness = 0.08
			mi.material_override = material
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
		elif mi.mesh != null:
			mi.gi_mode = GeometryInstance3D.GI_MODE_STATIC
			for surface_index in range(mi.mesh.get_surface_count()):
				var base := mi.get_active_material(surface_index) as BaseMaterial3D
				if base != null:
					var clean := base.duplicate() as BaseMaterial3D
					# Suppress tangent seams at packed atlas borders; retain actual color and roughness.
					clean.normal_enabled = false
					clean.albedo_texture = load("res://textures/baked/room_albedo_margin.png")
					mi.set_surface_override_material(surface_index, clean)
			var label := str(mi.name)
			if label.begins_with("Rose outer curtain") or label.begins_with("Curtain tie band"):
				var cloth := StandardMaterial3D.new()
				cloth.albedo_color = Color(0.63, 0.40, 0.39)
				cloth.roughness = 0.96
				cloth.cull_mode = BaseMaterial3D.CULL_DISABLED
				cloth.normal_enabled = true
				cloth.normal_texture = load("res://textures/woven_fine_normal.png")
				cloth.normal_scale = 0.14
				cloth.uv1_triplanar = true
				cloth.uv1_world_triplanar = true
				cloth.uv1_scale = Vector3.ONE * 24.0
				cloth.backlight_enabled = true
				cloth.backlight = Color(0.10, 0.055, 0.045)
				mi.material_override = cloth
			elif label.begins_with("Left wall") or label.begins_with("Right wall") or label.begins_with("Ceiling."):
				var plaster := StandardMaterial3D.new()
				plaster.albedo_color = Color(0.82, 0.79, 0.73)
				plaster.roughness = 0.96
				mi.material_override = plaster
	for child in node.get_children():
		_refine_transparent_fabric(child)

# Attach depth and construction details to the existing city volumes.
# These remain actual 3D geometry, never an image pasted across the window.

func attach_floor_surfaces()->bool:
	var imported:Node3D=get_node_or_null("ImportedRoom")
	if imported==null:return false
	var count:=0
	for item in imported.find_children("*","MeshInstance3D",true,false):
		if not str(item.name).to_lower().begins_with("oak floorboard"):continue
		var mesh:MeshInstance3D=item
		if mesh.mesh==null:continue
		var b:=StaticBody3D.new()
		b.collision_layer=524288
		b.collision_mask=0
		var shape:=CollisionShape3D.new()
		shape.shape=mesh.mesh.create_trimesh_shape()
		b.add_child(shape)
		mesh.add_child(b)
		count+=1
	print("ROOM_FLOOR_GEOMETRY surfaces=",count)
	return count>0


func clear_body_shift(start:Vector3,end:Vector3)->bool:
	# Conservatively reject torso and lower-leg sweep proxies against actual
	# solid room meshes. This is not full-body collision or human balance.
	for box in occluders:
		if box.end.y <= .08:continue
		for h in [.24,.52,.80,1.08,1.36]:
			var expanded:=box.grow(.13)
			var a:=start+Vector3.UP*float(h)
			var b:=end+Vector3.UP*float(h)
			if expanded.has_point(b) or expanded.intersects_segment(a,b)!=null:return false
	return true

func clear_foot_shift(a:Vector3,b:Vector3,toe_offset:Vector3)->bool:
	# Ankle and actual toe swept below the shin. The body sweep is still
	# checked independently as a torso; do not put its volume above an ankle.
	if toe_offset.length()>.35:return false
	for box in occluders:
		if box.end.y<=.08:continue
		var shield:=box.grow(.055)
		for t in [0.,.5,1.]:
			var tip:=toe_offset*float(t)
			var from:=a+tip
			var to:=b+tip
			if shield.has_point(from) or shield.has_point(to) or shield.intersects_segment(from,to)!=null:
				return false
	return true
