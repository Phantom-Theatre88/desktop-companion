
extends RefCounted
## Geometric evidence only: a finger-bone proxy near an observed box surface.
## No pressure, grasp or validity for non-box meshes is inferred.
const TOLERANCE:=.006
const MAX_TIP_OFFSET:=.022

static func surface_sample(box:MeshInstance3D, fingertip:Vector3)->Dictionary:
	if box==null or not box.is_visible_in_tree() or not box.mesh is BoxMesh:return {}
	var ext:Vector3=(box.mesh as BoxMesh).size*.5
	var basis:=box.global_transform.basis
	# Shape distance below is in metres only with a rigid unscaled transform.
	if absf(basis.x.length()-1.)>.001 or absf(basis.y.length()-1.)>.001 or absf(basis.z.length()-1.)>.001:return {}
	if absf(basis.x.dot(basis.y))>.001 or absf(basis.x.dot(basis.z))>.001 or absf(basis.y.dot(basis.z))>.001:return {}
	var local:=box.to_local(fingertip)
	var q:=local.abs()-ext
	var distance:=q.max(Vector3.ZERO).length()+minf(maxf(q.x,maxf(q.y,q.z)),0.)
	if not is_finite(distance):return {}
	return {"gap_m":snappedf(distance,.0001),
		"state":"surface_proxy" if absf(distance)<=TOLERANCE else ("penetrating" if distance<0. else "separated")}

static func fingertip(stage:Node3D, side:String)->Variant:
	if side not in ["left","right"]:return null
	var tip_key:=side+"IndexDistal"
	var mid_key:=side+"IndexIntermediate"
	if not stage.indices.has(tip_key) or not stage.indices.has(mid_key):return null
	var tip:Vector3=stage.rig.to_global(stage.p(tip_key))
	var mid:Vector3=stage.rig.to_global(stage.p(mid_key))
	var axis:=tip-mid
	if axis.length()<.003:return null
	return tip+axis.limit_length(MAX_TIP_OFFSET)*.55

static func observe(stage:Node3D, side:String, key:String, marker:MeshInstance3D)->Dictionary:
	var tip:Variant=fingertip(stage,side)
	if not tip is Vector3:return {}
	var sample:=surface_sample(marker,tip)
	if sample.is_empty():return {}
	sample["object"]=key
	sample["part"]=side+"IndexTipProxy"
	sample["force_n"]=null
	return sample


## Exact line/box intersection for the measured fingertip proxy. Reject a
## crossed thin obstacle even when both endpoints lie outside it.
static func crosses_box(box:MeshInstance3D,before:Vector3,after:Vector3)->bool:
	var ext:Vector3=(box.mesh as BoxMesh).size*.5
	var a:=box.to_local(before)
	var d:=box.to_local(after)-a
	var lo:=0.
	var hi:=1.
	for j in range(3):
		if absf(d[j])<.0000001:
			if a[j]<-ext[j] or a[j]>ext[j]:return false
			continue
		var t0:float=(-ext[j]-a[j])/d[j]
		var t1:float=(ext[j]-a[j])/d[j]
		lo=maxf(lo,minf(t0,t1))
		hi=minf(hi,maxf(t0,t1))
		if lo>hi:return false
	return true
