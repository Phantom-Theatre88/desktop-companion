extends RefCounted
## Conservative kinematic sweep of shoulder, elbow, wrist and palm. This
## keeps a candidate pose from committing; it is not tactile or force evidence.
const CHAIN:=["UpperArm","LowerArm","Hand","MiddleProximal"]
const RADII:=[.038,.030,.018]
const SUBSTEPS:=8

static func sample(stage:Node3D,side:String)->Array[Vector3]:
	var row:Array[Vector3]=[]
	if side not in ["left","right"] or not is_instance_valid(stage.rig):return row
	for name in CHAIN:
		var part:=side+str(name)
		if not stage.indices.has(part):return []
		var point:Vector3=stage.rig.to_global(stage.p(part))
		if not point.is_finite():return []
		row.append(point)
	return row

static func crossed(before:Array,after:Array,obstacles:Array)->bool:
	if before.size()!=4 or after.size()!=4:return true
	for item in obstacles:
		var bounds:AABB
		var inverse:=Transform3D.IDENTITY
		if item is AABB:
			bounds=item
		elif item is MeshInstance3D and is_instance_valid(item) and item.is_visible_in_tree() and item.mesh is BoxMesh:
			var basis:Basis=item.global_basis
			if not basis.is_finite() or absf(basis.determinant())<.00001:return true
			# A rigid oriented BoxMesh keeps the envelope tight. If scaled,
			# use a conservative global AABB to keep radii in metres.
			if basis.is_equal_approx(basis.orthonormalized()):
				inverse=item.global_transform.affine_inverse()
				bounds=item.get_aabb()
			else:
				bounds=item.global_transform*item.get_aabb()
		else:
			continue
		if not bounds.is_finite() or minf(bounds.size.x,minf(bounds.size.y,bounds.size.z))<=0.:return true
		for i in RADII.size():
			var a:Vector3=inverse*before[i]
			var b:Vector3=inverse*before[i+1]
			var c:Vector3=inverse*after[i]
			var d:Vector3=inverse*after[i+1]
			if not a.is_finite() or not b.is_finite() or not c.is_finite() or not d.is_finite():return true
			# Inflate each slice by the maximum distance between sampled points.
			# This covers the interpolated endpoint sweep; not unknown geometry.
			var motion:=maxf(a.distance_to(c),b.distance_to(d))
			var padded:=bounds.grow(float(RADII[i])+motion/(2.*SUBSTEPS))
			for frame in range(SUBSTEPS+1):
				var t:=float(frame)/SUBSTEPS
				var p:=a.lerp(c,t)
				var q:=b.lerp(d,t)
				if padded.has_point(p) or padded.has_point(q) or padded.intersects_segment(p,q)!=null:
					return true
	return false
