extends RefCounted
var stage:Node3D
var rig:Skeleton3D
var slots:Array=[]
var values:Dictionary={}
var palm_local:Dictionary={}

func _init(actor:Node3D)->void:
	stage=actor
	rig=actor.rig
	for side in ["left","right"]:
		var wrist:Vector3=stage.p(side+"Hand")
		var across:Vector3=stage.p(side+"IndexProximal")-stage.p(side+"LittleProximal")
		var line:Vector3=stage.p(side+"MiddleProximal")-wrist
		var normal:=across.cross(line).normalized()
		var towards_body:Vector3=(stage.p("hips")-wrist).normalized()
		if normal.dot(towards_body)<0.:normal=-normal
		var wrist_index:int=stage.indices[side+"Hand"]
		palm_local[side]=(rig.get_bone_global_pose(wrist_index).basis.inverse()*normal).normalized()
		for i in range(4):
			var digit:String=["Index","Middle","Ring","Little"][i]
			var base:String=side+digit
			var keys:Array=[base+"Proximal",base+"Intermediate",base+"Distal"]
			var incoming:Vector3=stage.p(keys[1])-stage.p(keys[0])
			for j in range(keys.size()):
				var key:String=keys[j]
				var bone:int=stage.indices[key]
				if j<2:
					incoming=stage.p(keys[j+1])-stage.p(key)
				var axis_world:=incoming.normalized().cross(normal).normalized()
				var axis:=rig.get_bone_global_pose(bone).basis.inverse()*axis_world
				slots.append({"id":bone,"name":key,"digit":i,"joint":j,"side":side,"axis":axis.normalized(),"rest":rig.get_bone_pose_rotation(bone)})
				values[key]=0.
		# The thumb opposes from its base; bending just the middle segment leaves it splayed.
		var keys:Array=[side+"ThumbMetacarpal",side+"ThumbProximal",side+"ThumbDistal"]
		for j in range(keys.size()):
			var key:String=keys[j]
			var b:int=stage.indices[key]
			var start:Vector3=stage.p(key)
			var incoming:Vector3=stage.p(keys[j+1])-start if j<2 else start-stage.p(keys[1])
			var toward:Vector3=(stage.p(side+"IndexProximal").lerp(stage.p(side+"IndexIntermediate"),.33)-start).normalized()
			var wanted:Vector3=(toward+normal*.26).normalized()
			var axis_thumb:=rig.get_bone_global_pose(b).basis.inverse()*incoming.normalized().cross(wanted).normalized()
			slots.append({"id":b,"name":key,"digit":4,"joint":j,"side":side,"axis":axis_thumb.normalized(),"rest":stage.neutral[key]})
			values[key]=0.

func palm_at_lap(side:String,blend:float)->void:
	var hand:int=stage.indices[side+"Hand"]
	var forward:Vector3=(stage.p(side+"MiddleProximal")-stage.p(side+"Hand")).normalized()
	var basis:=rig.get_bone_global_pose(hand).basis
	var palm:Vector3=basis*palm_local[side]
	var a:Vector3=palm-forward*palm.dot(forward)
	var b:Vector3=Vector3.DOWN-forward*Vector3.DOWN.dot(forward)
	if minf(a.length_squared(),b.length_squared())<.01:return
	var phi:=clampf(a.normalized().signed_angle_to(b.normalized(),forward),-1.05,1.05)
	var upper:=rig.get_bone_parent(hand)
	var pq:=rig.get_bone_global_pose(upper).basis.get_rotation_quaternion()
	var adjustment:=Quaternion(forward,phi*smoothstep(.35,1.,blend))
	rig.set_bone_pose_rotation(hand,(pq.inverse()*adjustment*pq*rig.get_bone_pose_rotation(hand)).normalized())

func apply(dt:float, lap:float, cadence:float, clock:float)->Dictionary:
	var magnitude:=0.
	var ring_peak:=0.
	var splay_samples:Array=[]
	var thumb_rotation:Dictionary={}
	var thumb_spread:Dictionary={}
	var tau:=1.-exp(-dt*(5.0+lap*2.3))
	for slot in slots:
		var i:int=slot.digit
		var j:int=slot.joint
		var side_bias:=1. if slot.side=="left" else -1.
		var relaxed:=float([.115,.171,.249,.326,.09][i])*float([1.,1.3,.58][j])
		var placed:=float([.026,.039,.081,.137,.155][i])*float([1.,.95,.5][j])
		var due:=lerpf(relaxed,placed,lap)+.012*cadence*(1.-lap)+side_bias*.007*sin(clock*2.+i*.58)
		if i==4:
			var base:=float([.26,.20,.10][j])
			var placed_thumb:=float([.18,.25,.14][j])
			due=lerpf(base,placed_thumb,lap)+(.035+.025*sin(clock*3.+side_bias*.90))*cadence
		var name:String=slot.name
		var next:=lerpf(float(values[name]),clampf(due,0.,.48),tau)
		values[name]=next
		var rest:Quaternion=slot.rest
		rig.set_bone_pose_rotation(slot.id,(rest*Quaternion(slot.axis,next)).normalized())
		var observed:=rest.angle_to(rig.get_bone_pose_rotation(slot.id))
		magnitude=maxf(magnitude,observed)
		if i==4:thumb_rotation[name]=observed
		if slot.digit==2:ring_peak=maxf(ring_peak,observed)
		if slot.digit==3 and slot.joint==0:splay_samples.append(observed)
	for side in ["left","right"]:
		var root:Vector3=stage.p(side+"ThumbMetacarpal")
		var thumb:Vector3=stage.p(side+"ThumbDistal")-root
		var index:Vector3=stage.p(side+"IndexIntermediate")-root
		thumb_spread[side]=thumb.angle_to(index)
	return {"joints":slots.size(),"peak_rad":magnitude,"ring_rad":ring_peak,"little_rad":splay_samples,
		"thumb_rotation_rad":thumb_rotation,"thumb_spread_rad":thumb_spread}
