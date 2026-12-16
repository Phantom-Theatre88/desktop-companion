extends SceneTree
const Witness=preload("res://nerva/object_contact_sensor.gd")

func _initialize()->void:
	call_deferred("run")

func box(body:PhysicsBody3D,size:Vector3,pos:Vector3)->void:
	var c:=CollisionShape3D.new()
	var geom:=BoxShape3D.new()
	geom.size=size
	c.shape=geom
	body.add_child(c)
	body.position=pos
	root.add_child(body)

func pad(at:Vector3,material:PhysicsMaterial)->AnimatableBody3D:
	var body:=AnimatableBody3D.new()
	body.sync_to_physics=false
	body.collision_layer=2
	body.collision_mask=4
	body.physics_material_override=material
	box(body,Vector3(.03,.055,.10),at)
	return body

func steps(n:int)->void:
	for i in n:await physics_frame

func run()->void:
	var rubber:=PhysicsMaterial.new()
	rubber.friction=1.
	rubber.rough=true
	var floor:=StaticBody3D.new()
	box(floor,Vector3(1.,.04,1.),Vector3(0.,-.02,0.))
	var load:=Witness.new()
	load.mass=.025
	load.lock_rotation=true
	load.collision_layer=4
	load.collision_mask=3
	load.physics_material_override=rubber
	var y:=.032
	box(load,Vector3(.06,.06,.06),Vector3(0.,y,0.))
	var thumb:=pad(Vector3(-.043,y,0.),rubber)
	thumb.rotation.z=.40
	var index:=pad(Vector3(.043,y,0.),rubber)
	index.rotation.z=-.40
	if not load.watch("lift-fixture","box","left",thumb,index):
		quit(2)
		return
	await steps(26)
	var table_receipt:=load.receipt("lift-fixture","box")
	print("NATIVE_TOUCH_JSON ",JSON.stringify(table_receipt))
	print("OPPOSING_WITHOUT_LIFT ",table_receipt," position ",load.position," thumbs ",thumb.position," ",index.position)
	if table_receipt.get("retention",{}).get("state")=="lifted_with_fingers_only":
		quit(3)
		return
	var lift:Dictionary={}
	for i in range(70):
		thumb.position.y+=.0008
		index.position.y+=.0008
		await physics_frame
		var frame:=load.receipt("lift-fixture","box")
		if frame.get("retention",{}).get("state")=="lifted_with_fingers_only":lift=frame
	print("LIFT_FREE_OBJECT ",lift," final ",load.receipt("lift-fixture","box")," pos ",load.position)
	if lift.is_empty() or lift.retention.other_contacts!=0 or float(lift.retention.lift_m)<.02:
		quit(4)
		return
	# Lower slightly without putting the object down. A new upward movement
	# is not required to keep the already observed airborne retention.
	for i in range(15):
		thumb.position.y-=.0008
		index.position.y-=.0008
		await physics_frame
	await steps(20)
	var stationary:=load.receipt("lift-fixture","box")
	print("NATIVE_HELD_JSON ",JSON.stringify(stationary))
	print("HELD_AFTER_LOWERING ",stationary)
	if stationary.get("retention",{}).get("state")!="lifted_with_fingers_only":
		quit(6)
		return
	thumb.position.x=-.10
	index.position.x=.10
	var released:Dictionary={}
	for i in range(30):
		await physics_frame
		var frame:=load.receipt("lift-fixture","box")
		if frame.get("retention",{}).get("state")=="separated_and_fell":released=frame
	print("NATIVE_LOSS_JSON ",JSON.stringify(released))
	print("LOAD_RELEASED ",released)
	if released.is_empty() or float(released.retention.fall_m)<.012:
		quit(5)
		return
	await steps(10)
	if load.receipt("lift-fixture","box").get("retention",{}).get("state")!="separated_and_fell":
		quit(7)
		return
	if not load.watch("new-act","box","left",thumb,index) or not load.receipt("lift-fixture","box").is_empty():
		quit(8)
		return
	await steps(8)
	if load.receipt("new-act","box").get("retention",{}).get("state")!="unverified":
		quit(9)
		return
	print("DYNAMIC_RETENTION_OK")
	quit()
