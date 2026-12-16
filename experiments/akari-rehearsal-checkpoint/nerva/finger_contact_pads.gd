extends Node3D
## Virtual fingerpad collision proxies, only for objects in an explicitly
## isolated manipulation layer. Input comes from actual current bone poses.
const HandSurface=preload("res://nerva/hand_contact.gd")
const RADIUS:=.005
var stage:Node3D
var side:=""
var thumb:AnimatableBody3D
var index:AnimatableBody3D
var ready_sample:=false

func _init(rig_stage:Node3D,hand_side:String,contact_layer:int)->void:
	stage=rig_stage
	side=hand_side
	if side not in ["left","right"] or contact_layer<=0 or (contact_layer & (contact_layer-1))!=0:return
	thumb=_pad(contact_layer)
	index=_pad(contact_layer)

func _pad(layer:int)->AnimatableBody3D:
	var body:=AnimatableBody3D.new()
	body.sync_to_physics=false
	body.collision_layer=0
	body.collision_mask=0
	var collision:=CollisionShape3D.new()
	var pad:=SphereShape3D.new()
	pad.radius=RADIUS
	collision.shape=pad
	body.add_child(collision)
	body.set_meta("contact_layer",layer)
	add_child(body)
	return body

func _physics_process(_dt:float)->void:
	if thumb==null or index==null:return
	var points:=positions()
	ready_sample=not points.is_empty()
	for b in [thumb,index]:
		b.collision_layer=int(b.get_meta("contact_layer")) if ready_sample else 0
	if ready_sample:
		thumb.global_position=points.thumb
		index.global_position=points.index

func positions()->Dictionary:
	if not is_instance_valid(stage) or not is_instance_valid(stage.rig):return {}
	var t:=side+"ThumbDistal"
	var p:=side+"ThumbProximal"
	if not stage.indices.has(t) or not stage.indices.has(p):return {}
	var distal:Vector3=stage.rig.to_global(stage.p(t))
	var proximal:Vector3=stage.rig.to_global(stage.p(p))
	var axis:=distal-proximal
	var point:Variant=HandSurface.fingertip(stage,side)
	if not point is Vector3 or axis.length()<.003 or not axis.is_finite() or not point.is_finite():return {}
	return {"thumb":distal+axis.limit_length(HandSurface.MAX_TIP_OFFSET)*.55,"index":point}
