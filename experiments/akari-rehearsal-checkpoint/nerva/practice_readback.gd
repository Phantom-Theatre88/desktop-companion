extends RefCounted
# Sample actual post-constraint joint rotations, not the requested pose.
const BONES=[["neck","head","spine","chest","leftUpperArm","rightUpperArm","leftLowerArm","rightLowerArm"],
	["hips","leftUpperLeg","rightUpperLeg","leftLowerLeg","rightLowerLeg","leftFoot","rightFoot","leftToes","rightToes"]]
var actor:Node3D
var previous:Array=[]
var sums:=[0.,0.]
var seen:=0
var window:=0.
var recipe:=-1

func _init(body:Node3D)->void:
	actor=body

func begin(choice:int)->void:
	recipe=choice
	previous=[]
	sums=[0.,0.]
	seen=0
	window=0.

func observe(dt:float)->void:
	if recipe<0:return
	window+=dt
	if window<.030:return
	var now:Array=[]
	for group in BONES:
		var frame:Array=[]
		for bone in group:
			var i:int=actor.indices[bone]
			frame.append(actor.rig.get_bone_pose_rotation(i).normalized())
		now.append(frame)
	if not previous.is_empty() and window<=.095:
		for k in range(BONES.size()):
			var energy:=0.
			for j in range(BONES[k].size()):
				var a:Quaternion=previous[k][j]
				var b:Quaternion=now[k][j]
				var speed:=a.angle_to(b)/window
				energy+=pow(speed,4)
			sums[k]+=energy/float(BONES[k].size())
		seen+=1
	previous=now
	window=0.

func snapshot()->Dictionary:
	return {"recipe":recipe,"samples":seen,"upper":pow(sums[0]/maxi(seen,1),.25),"legs":pow(sums[1]/maxi(seen,1),.25)}
