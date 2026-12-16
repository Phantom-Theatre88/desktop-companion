extends SceneTree
const Stage=preload("res://nerva/world.gd")
const Sensor=preload("res://nerva/object_contact_sensor.gd")
const Pads=preload("res://nerva/finger_contact_pads.gd")
const ISOLATED_LAYER:=262144

class RigStage extends Stage:
	var fixture_visible:=true
	func _ready()->void:
		set_process(false)
	func object_is_visible(key:String,_mid_motion:=false)->bool:
		return fixture_visible and key=="solid"

func _initialize()->void:
	call_deferred("run")
func ticks(n:int)->void:
	for i in n:await physics_frame

func run()->void:
	var stage:=RigStage.new()
	root.add_child(stage)
	if not stage.load_body() or not stage.load_constraints():
		quit(2)
		return
	for side in ["left","right"]:
		var pads:=Pads.new(stage,side,ISOLATED_LAYER)
		root.add_child(pads)
		await ticks(4)
		if not pads.ready_sample:
			quit(3)
			return
		var points:=pads.positions()
		var between:Vector3=points.index-points.thumb
		var length:=between.length()
		if length<.014:
			quit(4)
			return
		var object:=Sensor.new()
		object.set_meta("observed_id","solid")
		var marker:=MeshInstance3D.new()
		marker.mesh=BoxMesh.new()
		object.add_child(marker)
		object.gravity_scale=0.
		object.axis_lock_linear_x=true
		object.axis_lock_linear_y=true
		object.axis_lock_linear_z=true
		object.lock_rotation=true
		object.collision_layer=0
		object.collision_mask=ISOLATED_LAYER
		var hit:=CollisionShape3D.new()
		var geometry:=BoxShape3D.new()
		geometry.size=Vector3(.022,.022,length-.007)
		(marker.mesh as BoxMesh).size=geometry.size
		hit.shape=geometry
		object.add_child(hit)
		root.add_child(object)
		var center:Vector3=(points.thumb+points.index)*.5
		var up:=Vector3.UP if absf(between.normalized().y)<.95 else Vector3.RIGHT
		object.look_at_from_position(center,center+between,up)
		stage.phase=2
		stage.link_down=false
		stage.step=7
		stage.received={"id":"fixture","intent":"body_effect","object":"solid",
			"endpoint_effect":{"part":side+"Hand","relation":"near_opposing_surfaces"}}
		stage.local_finger_pads[side]=pads
		stage.object_markers["solid"]=marker
		stage.update_physical_hand_watch()
		if stage.hand_watch.is_empty():
			quit(5)
			return
		await ticks(12)
		var first:=stage.physical_hand_sample()
		print("VRM CONTACT ",side," ",first)
		if first.get("state")!="opposing_contact" or first.get("grasp_confirmed")!=false or first.get("step")!=7:
			quit(6)
			return
		# Change only the fixture position, never seed a motion policy.
		object.global_position+=Vector3.UP*.15
		await ticks(12)
		var second:=stage.physical_hand_sample()
		print("VRM SEPARATED ",side," ",second)
		if second.get("state")!="opposition_lost":
			quit(7)
			return
		stage.motor_on=false
		if not stage.physical_hand_sample().is_empty():
			quit(11)
			return
		stage.motor_on=true
		stage.step=8
		if not stage.physical_hand_sample().is_empty():
			quit(8)
			return
		stage.fixture_visible=false
		stage.update_physical_hand_watch()
		if not stage.hand_watch.is_empty() or not object.receipt("fixture","solid").is_empty():
			quit(9)
			return
		stage.fixture_visible=true
		object.set_meta("observed_id","different")
		stage.update_physical_hand_watch()
		if not stage.hand_watch.is_empty():
			quit(10)
			return
		object.queue_free()
		pads.queue_free()
		await ticks(2)
	print("WORLD_PHYSICAL_HAND_OK")
	quit()
