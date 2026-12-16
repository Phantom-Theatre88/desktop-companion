extends SceneTree
const Witness=preload("res://nerva/object_contact_sensor.gd")
func _initialize()->void:
	call_deferred("run")
func shape(body:PhysicsBody3D,size:Vector3,pos:Vector3)->void:
	var surface:=CollisionShape3D.new()
	var box:=BoxShape3D.new()
	box.size=size
	surface.shape=box
	body.add_child(surface)
	root.add_child(body)
	body.position=pos
func frames(n:int)->void:
	for i in n:await physics_frame
func run()->void:
	var object:=Witness.new()
	object.gravity_scale=0.
	object.axis_lock_linear_x=true
	object.axis_lock_linear_y=true
	object.axis_lock_linear_z=true
	object.lock_rotation=true
	shape(object,Vector3(.06,.055,.065),Vector3.ZERO)
	var thumb:=StaticBody3D.new()
	var index:=StaticBody3D.new()
	var other:=StaticBody3D.new()
	shape(thumb,Vector3(.025,.021,.021),Vector3(-.040,0.,0.))
	shape(index,Vector3(.025,.021,.021),Vector3(.14,0.,0.))
	shape(other,Vector3(.025,.021,.021),Vector3(.040,0.,.016))
	if not object.watch("experiment","target","left",thumb,index):
		quit(2)
		return
	await frames(10)
	var first:=object.receipt("experiment","target")
	print("SINGLE ",first)
	if first.get("state")!="unconfirmed" or first.get("thumb_contact")!=true or first.get("index_contact")!=false:
		quit(3)
		return
	other.position.x=.4
	index.position.x=.040
	await frames(10)
	var contact:=object.receipt("experiment","target")
	print("OPPOSED ",contact)
	if contact.get("state")!="opposing_contact" or contact.get("grasp_confirmed")!=false or not object.receipt("other","target").is_empty() or not object.receipt("experiment","another").is_empty():
		quit(4)
		return
	index.position.x=.14
	await frames(10)
	var release:=object.receipt("experiment","target")
	print("LOST ",release)
	if release.get("state")!="opposition_lost" or release.get("index_contact")!=false or release.get("physics_frame",0)<=contact.get("physics_frame",0):
		quit(5)
		return
	if not object.watch("new","target","right",thumb,index) or not object.receipt("experiment","target").is_empty():
		quit(6)
		return
	await frames(8)
	if object.receipt("new","target").get("state")!="unconfirmed":
		quit(7)
		return
	print("CONTACT_SENSOR_OK")
	quit()
