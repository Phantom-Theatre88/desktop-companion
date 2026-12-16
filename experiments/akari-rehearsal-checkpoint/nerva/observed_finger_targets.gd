extends RefCounted
## Two opposing surface targets from measured face evidence only. It neither
## chooses an object nor commands the hand. Unseen faces remain unknown.
const Surface=preload("res://nerva/hand_contact.gd")
const Pad=preload("res://nerva/finger_contact_pads.gd")
const EDGE_MARGIN:=.002
const MAX_SAMPLE_DRIFT:=.0004
const MAX_STANDOFF:=.002
const MAX_EVIDENCE_MS:=1000

## Keep only first-hit evidence from the chosen collider. The caller owns
## observation times and ray directions; this function does not see through
## occlusion or send rays from a fabricated camera position itself.
static func measured_face(hit:Dictionary, collider:CollisionObject3D)->Dictionary:
	if not is_instance_valid(collider) or hit.get("rid")!=collider.get_rid():return {}
	var p:Variant=hit.get("position")
	var n:Variant=hit.get("normal")
	if not p is Vector3 or not n is Vector3 or not p.is_finite() or not n.is_finite():return {}
	return {"position":p,"normal":n,"source":collider.get_rid(),
		"pose":collider.global_transform,"observed_ms":Time.get_ticks_msec()}

static func sites_for_box(box:MeshInstance3D, positions:Dictionary, face_samples:Array)->Dictionary:
	if not is_instance_valid(box):return {}
	var thumb:Variant=positions.get("thumb")
	var index:Variant=positions.get("index")
	if not thumb is Vector3 or not index is Vector3 or not thumb.is_finite() or not index.is_finite():
		return {}
	if Surface.surface_sample(box,thumb).is_empty():return {}
	var half:Vector3=(box.mesh as BoxMesh).size*.5
	if not half.is_finite() or minf(half.x,minf(half.y,half.z))<=EDGE_MARGIN:return {}
	var faces:Dictionary={}
	for sample in face_samples:
		if not sample is Dictionary:continue
		var point:Variant=sample.get("position")
		var normal:Variant=sample.get("normal")
		if not point is Vector3 or not normal is Vector3 or not point.is_finite() or not normal.is_finite():
			continue
		if absf(normal.length()-1.)>.01:continue
		var local_normal:Vector3=box.global_basis.inverse()*normal
		var local_point:=box.to_local(point)
		for axis in 3:
			if absf(local_normal[axis])<.999:continue
			var sign_value:=1 if local_normal[axis]>0. else -1
			if absf(local_point[axis]-sign_value*half[axis])>MAX_SAMPLE_DRIFT:continue
			var inside:=true
			for j in 3:
				if j!=axis and absf(local_point[j])>half[j]-EDGE_MARGIN:inside=false
			if not inside:continue
			var key:=axis*2+(1 if sign_value>0 else 0)
			if not faces.has(key):faces[key]=[]
			faces[key].append({"position":point,"normal":normal})
	var best:Dictionary={}
	var cost:=INF
	for axis in 3:
		var lo:int=axis*2
		if not faces.has(lo) or not faces.has(lo+1):continue
		for a in faces[lo]:
			for b in faces[lo+1]:
				# Contact normals must oppose along the line of support, not
				# merely be on opposite surfaces at opposite ends of an object.
				var joining:Vector3=(a.position-b.position).normalized()
				if absf(joining.dot(a.normal))<.8:continue
				for flip in [false,true]:
					var t:Dictionary=b if flip else a
					var i:Dictionary=a if flip else b
					var tp:Vector3=t.position+t.normal*(Pad.RADIUS+MAX_STANDOFF)
					var ip:Vector3=i.position+i.normal*(Pad.RADIUS+MAX_STANDOFF)
					# Reject a geometrically nearer pair on the far side of
					# the material if either fingertip crosses its volume.
					if Surface.crosses_box(box,thumb,tp) or Surface.crosses_box(box,index,ip):continue
					var metric:float=thumb.distance_squared_to(tp)+index.distance_squared_to(ip)
					if metric<cost:
						cost=metric
						best={"thumb":tp,"index":ip}
	return best

## One measured calibration increment. Never an actual-contact receipt.
static func jog_observed_pair(controller:RefCounted,pads:Node3D,box:MeshInstance3D,source:CollisionObject3D,samples:Array,obstacles:Array=[])->Dictionary:
	if not is_instance_valid(pads) or not is_instance_valid(source) or not is_instance_valid(box) or (box.get_parent()!=source and source.get_parent()!=box):
		return {"state":"unavailable"}
	controller.finish_probe()
	var observed:Array=[]
	for sample in samples:
		if not sample is Dictionary or sample.get("source")!=source.get_rid():continue
		var pose:Variant=sample.get("pose")
		var time_ms:Variant=sample.get("observed_ms")
		if not pose is Transform3D or not pose.is_equal_approx(source.global_transform) or not time_ms is int:continue
		var age:=Time.get_ticks_msec()-int(time_ms)
		if age>=0 and age<=MAX_EVIDENCE_MS:observed.append(sample)
	var targets:=sites_for_box(box,pads.positions(),observed)
	if targets.is_empty():return {"state":"opposing_faces_not_available"}
	var guards:=obstacles.duplicate()
	if not guards.has(box):guards.append(box)
	return controller.jog_finger_pair(pads,targets,guards)
