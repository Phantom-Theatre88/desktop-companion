extends SceneTree
const Stage=preload("res://live_stage.gd")
const Sensor=preload("res://nerva/object_contact_sensor.gd")
const Pads=preload("res://nerva/finger_contact_pads.gd")
const ISOLATED_LAYER:=262144

class RigStage extends Stage:
	func _ready()->void:
		set_process(false)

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
		hit.shape=geometry
		object.add_child(hit)
		root.add_child(object)
		var center:Vector3=(points.thumb+points.index)*.5
		var up:=Vector3.UP if absf(between.normalized().y)<.95 else Vector3.RIGHT
		object.look_at_from_position(center,center+between,up)
		if not object.watch("fixture","solid",side,pads.thumb,pads.index):
			quit(5)
			return
		await ticks(12)
		var first:=object.receipt("fixture","solid")
		print("VRM CONTACT ",side," ",first)
		if first.get("state")!="opposing_contact" or first.get("grasp_confirmed")!=false:
			quit(6)
			return
		# Change only the fixture position, never seed a motion policy.
		object.global_position+=Vector3.UP*.15
		await ticks(12)
		var second:=object.receipt("fixture","solid")
		print("VRM SEPARATED ",side," ",second)
		if second.get("state")!="opposition_lost":
			quit(7)
			return
		object.queue_free()
		pads.queue_free()
		await ticks(2)
	print("AVATAR_CONTACT_SENSOR_OK")
	quit()
