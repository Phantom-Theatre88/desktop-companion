extends RefCounted
# Character owns motion; Ghost supplies meanings and never joint values.
const HandPose=preload("res://nerva/locomotion-candidate/hand.gd")
var hands:RefCounted
var hand_state:Dictionary={}
var stage:Node3D
var rig:Skeleton3D
var feet:Dictionary={}
var hip_rest:Vector3
var hold_anchor:Dictionary={}
var planted_yaw:Dictionary={}
var swing_side:=""
var support_side:=""
var swing_start:=0.
var swing_length:=.36
var swing_ground:=Vector3.ZERO
var swing_from:=Vector3.ZERO
var swing_to:=Vector3.ZERO
var swing_angle_from:=0.
var swing_angle_to:=0.
var swing_height:=0.
var settled_at:=0.
var adjusted_during_trial:=false
var swing_phase:=""
var planted_pose_yaw:=0.
var clock:=0.0
var spine:=0.0
var chest:=0.0
var pelvis:=0.0
var weight:=0.0
var crouch:=0.0
var resting:=0.0
var affect:=Vector3(.6,.6,.5)
var last_unwrapped:=0.0
var blink_due:=3.2
var eyelids:Array=[]
var smile:Array=[]
var mouth:Array=[]
var lip_seal:Array=[]
var smile_upper:Array=[]
var foot_error:=0.0
var learning:=true
var gain:=0.84
var samples:=0
var trace:Array=[]
var max_contact_error:=0.0
var trial_start:=0.0
var tick_at:=0.0

func _init(s:Node3D) -> void:
	stage=s
	rig=s.rig
	hands=HandPose.new(s)
	hip_rest=rig.get_bone_pose_position(s.indices["hips"])
	for side in ["left","right"]:
		var upper:int=s.indices[side+"UpperLeg"]
		var knee:int=s.indices[side+"LowerLeg"]
		var foot:int=s.indices[side+"Foot"]
		var initial:=rig.get_bone_global_pose(foot)
		var a:Vector3=s.p(side+"UpperLeg")
		var b:Vector3=s.p(side+"LowerLeg")
		feet[side]={"upper":upper,"knee":knee,"foot":foot,"anchor":initial.origin,
			"orientation":initial.basis.get_rotation_quaternion(),"l1":a.distance_to(b),"l2":b.distance_to(initial.origin)}
		hold_anchor[side]=initial.origin
		planted_yaw[side]=0.
	var raw:=FileAccess.get_file_as_bytes("res://assets/pixiv-baseline.vrm")
	var doc:Dictionary=JSON.parse_string(raw.slice(20,20+raw.decode_u32(12)).get_string_from_utf8())
	var preset:Dictionary=doc.extensions.VRMC_vrm.get("expressions",{}).get("preset",{})
	eyelids=binds(doc,preset.get("blink",{}))
	smile=binds(doc,preset.get("happy",{}))
	for shape in ["aa","ih","ou","ee","oh"]:
		mouth.append(binds(doc,preset.get(shape,{})))
	# This rig's zero viseme is the rest mesh, not an explicit closed mouth.
	for node in stage.avatar.find_children("*","MeshInstance3D",true,false):
		for i in range(node.get_blend_shape_count()):
			var shape_name:=String(node.mesh.get_blend_shape_name(i))
			if shape_name.ends_with("Fcl_MTH_Close"):
				lip_seal.append([node,i,1.])
			elif shape_name.ends_with("Fcl_BRW_Joy"):
				smile_upper.append([node,i,1.])
			elif shape_name.ends_with("Fcl_EYE_Joy"):
				smile_upper.append([node,i,.42])
	# The whole-face Joy preset includes a mouth that opens. On rigs with a
	# separate lip seal and upper-face smile, never mix Joy into the lips.
	if not lip_seal.is_empty() and not smile_upper.is_empty():
		morph(smile,0.)
		smile=smile_upper
	set_mouth([])

func mouth_ready()->bool:
	return mouth.size()==5 and not mouth.any(func(binding:Array)->bool:return binding.is_empty())

func set_mouth(weights:Array)->void:
	var articulation:=0.
	for i in range(mouth.size()):
		var weight:=clampf(float(weights[i]),0.,1.) if i<weights.size() else 0.
		articulation+=weight
		morph(mouth[i],weight)
	morph(lip_seal,1.-smoothstep(.025,.62,articulation))

func read_lip_seal()->float:
	return observed_morph(lip_seal)

func read_mouth()->Array:
	return mouth.map(func(binding:Array)->float:return observed_morph(binding))


func binds(doc:Dictionary,item:Dictionary)->Array:
	var out:Array=[]
	for bind in item.get("morphTargetBinds",[]):
		var name:=str(doc.nodes[int(bind.node)].name)
		for node in stage.avatar.find_children("*","MeshInstance3D",true,false):
			var index:=int(bind.index)
			if node.name==name and index<node.get_blend_shape_count():
				out.append([node,index,float(bind.weight)])
	return out

func morph(list:Array, amount:float)->void:
	for pair in list:
		var m:MeshInstance3D=pair[0]
		m.set_blend_shape_value(pair[1],pair[2]*amount)

func observed_morph(list:Array)->float:
	if list.is_empty():return -1.
	var pair:Array=list[0]
	var model:MeshInstance3D=pair[0]
	return model.get_blend_shape_value(int(pair[1]))

func rate(a:float,b:float,dt:float,speed:float)->float:
	return lerpf(a,b,1.-exp(-dt*speed))

func aim(index:int, current:Vector3, wanted:Vector3)->void:
	if minf(current.length_squared(),wanted.length_squared())<.0000001:return
	var parent:=rig.get_bone_parent(index)
	var pq:=rig.get_bone_global_pose(parent).basis.get_rotation_quaternion()
	var swing:=Quaternion(current.normalized(),wanted.normalized())
	rig.set_bone_pose_rotation(index,(pq.inverse()*swing*pq*rig.get_bone_pose_rotation(index)).normalized())

func update_feet(target:float, active:bool)->void:
	if swing_side=="":
		swing_phase=""
		if clock<settled_at+.16:return
		var angle:=0.
		if active and absf(target)>=.72:angle=clampf(target*.44,-.48,.48)
		if not active and absf(planted_pose_yaw)<.04:return
		if absf(angle-planted_pose_yaw)<.065:return
		if active and clock-trial_start<.44:return
		# Start a weight shift before lifting a foot. The other shoe remains fixed.
		swing_side="left" if angle-planted_pose_yaw>0. else "right"
		if absf(float(planted_yaw[swing_side])-angle)<.065:
			swing_side="right" if swing_side=="left" else "left"
		support_side="right" if swing_side=="left" else "left"
		swing_start=clock
		swing_from=hold_anchor[swing_side]
		var a:Vector3=feet[swing_side].anchor
		var b:Vector3=feet[support_side].anchor
		var center:Vector3=(a+b)*.5
		swing_to=center+Basis(Vector3.UP,angle)*(a-center)
		swing_angle_from=float(planted_yaw[swing_side])
		swing_angle_to=angle
		swing_height=0.
	var stage_phase:=clampf((clock-swing_start-.13)/swing_length,0.,1.)
	swing_phase="shift" if stage_phase<.01 else ("swing" if stage_phase<.99 else "contact")
	var ease:=smoothstep(0.,1.,stage_phase)
	swing_ground=swing_from.lerp(swing_to,ease)
	swing_height=.022*sin(PI*ease)
	if stage_phase>=1.:
		hold_anchor[swing_side]=swing_to
		planted_yaw[swing_side]=swing_angle_to
		planted_pose_yaw=(float(planted_yaw["left"])+float(planted_yaw["right"]))*.5
		adjusted_during_trial=true
		swing_side=""
		settled_at=clock

func plant(side:String)->float:
	var leg:Dictionary=feet[side]
	var a:=rig.get_bone_global_pose(leg.upper).origin
	var k:=rig.get_bone_global_pose(leg.knee).origin
	var f:=rig.get_bone_global_pose(leg.foot).origin
	var target:Vector3=hold_anchor[side]
	var foot_yaw:=float(planted_yaw[side])
	if swing_side==side:
		target=swing_ground+Vector3.UP*swing_height
		var pct:=smoothstep(0.,1.,clampf((clock-swing_start-.13)/swing_length,0.,1.))
		foot_yaw=lerpf(swing_angle_from,swing_angle_to,pct)
	var v:Vector3=target-a
	var direction:=v.normalized()
	var d:=clampf(v.length(),absf(leg.l1-leg.l2)+.00001,leg.l1+leg.l2-.00001)
	var along:float=(leg.l1*leg.l1-leg.l2*leg.l2+d*d)/(2.*d)
	var pole:=Vector3.BACK
	var normal:Vector3=(pole-direction*direction.dot(pole)).normalized()
	var knee:=a+direction*along+normal*sqrt(maxf(0.,leg.l1*leg.l1-along*along))
	aim(leg.upper,k-a,knee-a)
	var actual_k:=rig.get_bone_global_pose(leg.knee).origin
	aim(leg.knee,rig.get_bone_global_pose(leg.foot).origin-actual_k,target-actual_k)
	var pq:=rig.get_bone_global_pose(leg.knee).basis.get_rotation_quaternion()
	rig.set_bone_pose_rotation(leg.foot,pq.inverse()*Quaternion(Vector3.UP,foot_yaw)*leg.orientation)
	var actual:=rig.get_bone_global_pose(leg.foot).origin
	return actual.distance_to(target)

func begin()->void:
	trace.clear()
	tick_at=0.
	max_contact_error=0.
	trial_start=clock
	adjusted_during_trial=false


func apply(dt:float, command:Dictionary, target:float, pitch:float, active:bool)->void:
	clock+=dt
	var intent:=str(command.get("intent","idle")) if active else "idle"
	var a:Dictionary=command.get("ghost_affect",{}) if active else {}
	affect=affect.lerp(Vector3(float(a.get("mood",.6)),float(a.get("comfort",.6)),float(a.get("social",.5))),1.-exp(-dt*2.))
	var energy:=clampf(float(command.get("expression_energy",1.)) if active else 1.,.70,1.20)
	var quiet:=clampf(1.-affect.y,.0,1.)
	var late_gate:=smoothstep(.29,.53,clock-trial_start)
	# The torso can turn and settle without ever requesting the legs.
	var needs_lower:=smoothstep(.27,.49,absf(target))
	var asleep:=1. if intent=="sleep" else (.44 if intent=="drowsy" else 0.)
	resting=rate(resting,asleep,dt,2.1)
	spine=rate(spine,.21*target,dt,6.)
	chest=rate(chest,.38*target,dt,6.5*energy)
	if intent!="change_view":update_feet(target,active)
	pelvis=rate(pelvis,.12*target*needs_lower*late_gate+.32*planted_pose_yaw,dt,3.)
	var support_transfer:=0.
	if swing_side!="":
		var outside:Vector3=feet[support_side].anchor
		var inside:Vector3=feet[swing_side].anchor
		var transfer_env:=smoothstep(0.,.14,clock-swing_start)*(1.-smoothstep(.32,.52,clock-swing_start))
		support_transfer=(outside.x-inside.x)*.24*transfer_env
	weight=rate(weight,target*needs_lower*late_gate*.080*gain+.0035*sin(clock*1.14)+support_transfer,dt,3.2)
	crouch=rate(crouch,.008+.010*resting+.015*absf(weight)+.007*float(swing_side!=""),dt,3.1)
	var breath:=.008*sin(clock*(2.05-.32*resting))+.0018*sin(clock*.72)
	for side in ["left","right"]:
		for k in ["UpperLeg","LowerLeg","Foot","Toes"]:
			var key:String=side+k
			if stage.indices.has(key):rig.set_bone_pose_rotation(stage.indices[key],stage.neutral[key])
	var hip_index:int=stage.indices["hips"]
	var parent:=rig.get_bone_parent(hip_index)
	var basis:=rig.get_bone_global_pose(parent).basis if parent>=0 else Basis.IDENTITY
	rig.set_bone_pose_position(hip_index,hip_rest+basis.inverse()*Vector3(weight,-crouch,-.003*resting))
	stage.rotate_from_neutral("hips",.025*resting,pelvis,0.)
	stage.rotate_from_neutral("spine",.067*resting,spine,-weight*.4)
	stage.rotate_from_neutral("chest",.08*resting+breath,chest,quiet*.018-weight*.28)
	var awake:=1.-resting
	var shoulder_center:Vector3=stage.p("chest")
	for side in ["left","right"]:
		var sign:float=1. if side=="left" else -1.
		var arm_counter:=(-.16*chest*energy+sign*(.008*sin(clock*1.65)+.026*quiet))*awake
		var courtesy:=0.
		if intent=="acknowledge":
			var response_t:=clock-trial_start
			courtesy=energy*smoothstep(.16,.34,response_t)*(1.-smoothstep(.37,.71,response_t))
		var asym:=.025 if side=="left" else 0.
		var arm_lead:=arm_counter-(.013+.030*courtesy+asym)*awake
		var elbow_flex:=-(.102+asym+.042*quiet+.047*courtesy)*awake-.020*resting
		stage.rotate_from_neutral(side+"Shoulder",0.,0.,sign*(.012*quiet+.22*breath))
		var out:=signf(stage.p(side+"UpperArm").x-shoulder_center.x)
		stage.rotate_from_neutral(side+"UpperArm",arm_lead,0.,out*(.075+.018*resting-.010*affect.z))
		stage.rotate_from_neutral(side+"LowerArm",elbow_flex,0.,sign*-.030*awake)
		stage.rotate_from_neutral(side+"Hand",.035*awake-.02*resting,0.,sign*(.023*awake+.008*sin(clock*2.7)))
	hand_state=hands.apply(dt,resting*.15,maxf(absf(chest)*.6+.3*resting,.08),clock)
	foot_error=maxf(plant("left"),plant("right"))
	max_contact_error=maxf(max_contact_error,foot_error)
	if clock>=blink_due+.16:
		blink_due+=3.3+1.2*sin(clock*.73)+resting*1.4
	var blink:=maxf(0.,1.-absf(clock-blink_due)/.105)
	morph(eyelids,maxf(blink,resting*.95))
	morph(smile,smoothstep(.57,.83,affect.x)*affect.z*.27)
	if active and clock-trial_start>=tick_at:
		tick_at+=.075
		trace.append({"t":clock-trial_start,"intent":intent,"goal_yaw_rad":target,"spine_rad":spine,"chest_rad":chest,
			"pelvis_rad":pelvis,"hip_x_m":weight,"foot_error_m":foot_error,"upper_arm_xyz":vector(stage.p("leftLowerArm")),
			"foot_xyz":vector(stage.p("leftFoot")),"right_foot_xyz":vector(stage.p("rightFoot")),
			"swing_side":swing_side,"swing_phase":swing_phase,"swing_height_m":swing_height if swing_side!="" else 0.,"blink":blink,"breath":breath,"mood":affect.x})

func quaternion_list(q:Quaternion)->Array:
	return [q.x,q.y,q.z,q.w]

func vector(v:Vector3)->Array:
	return [v.x,v.y,v.z]

func finish(target:float, outcome:String)->Dictionary:
	var before:=gain
	# Instrumented static-contact practice: calibrate the amplitude of a weight shift
	# from the actual model readback, not from an applied-frame acknowledgement.
	var commanded:=target*smoothstep(.27,.49,absf(target))
	var measured_x:float=stage.p("hips").x-float(stage.hip_origin_x)
	var target_x:=commanded*.050
	var error:=target_x-measured_x
	if learning and swing_side=="" and not adjusted_during_trial and outcome in ["observed","acknowledged"] and absf(commanded)>.21 and max_contact_error<.008:
		var adjustment:=clampf(.30*error/(commanded*.08),-.045,.045)
		gain=clampf(gain+adjustment,.65,1.25)
		samples+=1
	return {"trace":trace.duplicate(true),"actual_hip_xyz":vector(stage.p("hips")),"foot_max_m":max_contact_error,
		"target_weight_m":target_x,"weight_error_m":error,"gain_before":before,"gain_after":gain,"samples":samples,
		"hands":hand_state,"blink_bindings":eyelids.size(),"smile_bindings":smile.size(),"learning":learning,"status":outcome,
		"face_readback":{"smile":observed_morph(smile),"blink":observed_morph(eyelids)},
		"pose_readback":{"chest_quaternion":quaternion_list(stage.rig.get_bone_pose_rotation(stage.indices["chest"]))}}
