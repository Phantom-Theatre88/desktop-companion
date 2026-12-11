extends RefCounted
const HandPose=preload("res://nerva/locomotion-candidate/hand.gd")
var hand_pose:RefCounted
# Low-level Character motor task: provide a target from Ghost; never invent the target.
var stage:Node3D
var solver:RefCounted
var feet:Dictionary={}
var legs_root:Dictionary={}
var toe_offset:Dictionary={}
var toe_hinge_enabled:=true
var heel_landing:Dictionary={}
var heel_angle:Dictionary={"left":-.155,"right":-.155}
var landing_blend:=true
var hip_base:Vector3
var hip_floor:float
var neutral_hip:Vector3
var travel:=0.
var desired:=0.
var seat_height:=0.
var seat_depth:=0.
var sit:=0.
var want_seat:=false
var moving_side:=""
var previous_side:="right"
var begin_foot:Vector3
var end_foot:Vector3
var step_t:=0.
var settle_t:=.1
var speed:=.38
var stride_limit:=.19
var step_period:=.48
var walk_velocity:=0.
var body_carry:=1.
var brake_curve:=.69
var lateral_weight:=0.
var rise_fall:=0.
var arm_phase:=0.
var elbow_phase:=0.
var hand_phase:=0.
var jointed_arms:=false
var open_stride:=false
var torso_counter:=false
var pelvis_wave:=0.
var shoulder_wave:=0.
var last_landing_span:=0.
var trunk_twist:=0.
var adaptive_down:=0.
var support_error:=0.
var swing_peak:=0.
var cycles:=0
var heading:=0.
var turn_goal:=0.
var foot_heading:Dictionary={"left":0.,"right":0.}
var turn_start:=0.
var turn_side:=""
var turning_from:=0.
var turning_foot_from:Vector3
var turning_foot_to:Vector3
var turn_center:=Vector3.ZERO

func _init(actor:Node3D,motor:RefCounted)->void:
	stage=actor
	solver=motor
	hand_pose=HandPose.new(actor)
	hip_base=actor.p("hips")
	neutral_hip=solver.hip_rest
	hip_floor=hip_base.y
	for side in ["left","right"]:
		feet[side]=solver.feet[side].anchor
		legs_root[side]=stage.p(side+"UpperLeg")
		toe_offset[side]=stage.p(side+"Toes")-stage.p(side+"Foot")
		heel_landing[side]=-20.

func walk_to(target_m:float)->void:
	if sit>.02:return
	desired=clampf(target_m,-1.2,1.2)

func seat(y:float,depth:float)->void:
	if not stationary() or not turned():return
	if y<.34 or y>.55 or depth<.13 or depth>.32:return
	seat_height=y
	seat_depth=depth
	want_seat=true

func turn_to(angle:float)->void:
	if stationary() and sit<.005:
		turn_goal=clampf(angle,-PI*.5,PI*.5)
		turn_center=Vector3(0.,0.,travel)

func foot_roll_settled()->bool:
	if not landing_blend:return true
	for side in ["left","right"]:
		if solver.clock-float(heel_landing[side]) < .18:return false
	return true

func turned()->bool:
	return absf(heading-turn_goal)<.04 and turn_side=="" and absf(float(foot_heading["left"])-turn_goal)<.02 and absf(float(foot_heading["right"])-turn_goal)<.02

func stationary()->bool:
	var l:Vector3=feet["left"]
	var r:Vector3=feet["right"]
	return absf(desired-travel)<.018 and moving_side=="" and (not is_zero_approx(turn_goal) and turned() or absf(l.z-desired)<.016 and absf(r.z-desired)<.016)

func stand()->void:
	want_seat=false

func pose(key:String,pitch:float,roll:float,root:bool=false,twist:float=0.)->void:
	var rig:Skeleton3D=stage.rig
	var i:int=stage.indices[key]
	var parent:int=rig.get_bone_parent(i)
	var pq:=rig.get_bone_global_pose(parent).basis.get_rotation_quaternion() if parent>=0 else Quaternion.IDENTITY
	var facing:=Quaternion(Vector3.UP,heading)
	var delta:=facing*Quaternion.from_euler(Vector3(pitch,twist,roll))*facing.inverse()
	if root:delta=delta*facing
	rig.set_bone_pose_rotation(i,(pq.inverse()*delta*pq*stage.neutral[key]).normalized())

func solve_wrist(side:String,target:Vector3,across:Vector3)->void:
	var rig:Skeleton3D=stage.rig
	var shoulder:Vector3=stage.p(side+"UpperArm")
	var elbow:Vector3=stage.p(side+"LowerArm")
	var wrist:Vector3=stage.p(side+"Hand")
	var a:=shoulder.distance_to(elbow)
	var b:=elbow.distance_to(wrist)
	var to:=target-shoulder
	var direction:=to.normalized()
	var d:=clampf(to.length(),absf(a-b)+.0001,a+b-.0001)
	var along:float=(a*a-b*b+d*d)/(2.*d)
	var pole:Vector3=(Vector3.DOWN+across*.74+Basis(Vector3.UP,heading)*Vector3.FORWARD*.24).normalized()
	var side_axis:=(pole-direction*pole.dot(direction)).normalized()
	var bend:=shoulder+direction*along+side_axis*sqrt(maxf(0.,a*a-along*along))
	var upper:int=stage.indices[side+"UpperArm"]
	var lower:int=stage.indices[side+"LowerArm"]
	solver.aim(upper,elbow-shoulder,bend-shoulder)
	var actual_elbow:Vector3=rig.get_bone_global_pose(lower).origin
	solver.aim(lower,stage.p(side+"Hand")-actual_elbow,target-actual_elbow)

func orient_for_lap(side:String,lap_line:Vector3,blend:float)->void:
	var wrist:Vector3=stage.p(side+"Hand")
	var hand_line:Vector3=(stage.p(side+"MiddleProximal")-wrist).normalized()
	if blend>.22:
		solver.aim(stage.indices[side+"Hand"],hand_line,hand_line.lerp(lap_line,smoothstep(.22,.88,blend)))
		hand_pose.palm_at_lap(side,blend)

func place_hand(side:String,blend:float)->Dictionary:
	if blend<.003:return {}
	var wrist:Vector3=stage.p(side+"Hand")
	var start_pad:Vector3=wrist.lerp(stage.p(side+"MiddleProximal"),.59)
	var thigh:Vector3=stage.p(side+"UpperLeg")
	var knee:Vector3=stage.p(side+"LowerLeg")
	var across:Vector3=stage.p(side+"UpperArm")-stage.p("chest")
	across.y=0.
	across=across.normalized()
	var lap_line:=Vector3(knee.x-thigh.x,.0,knee.z-thigh.z).normalized()
	# Follow each knee rather than blending towards a fixed world-space wrist pose.
	# Joint-center-to-surface calibration for this particular VRM, not a collision mesh.
	var surface:Vector3=thigh.lerp(knee,.83)+Vector3.UP*.052+across*.013
	var pad_target:=start_pad.lerp(surface+Vector3.UP*.009,blend)
	var offset:Vector3=lap_line*start_pad.distance_to(wrist)
	solve_wrist(side,pad_target-(start_pad-wrist).lerp(offset,blend),across)
	orient_for_lap(side,lap_line,blend)
	for iteration in range(3):
		var before:Vector3=stage.p(side+"Hand")
		var pad:Vector3=before.lerp(stage.p(side+"MiddleProximal"),.59)
		var error:=pad_target-pad
		if error.length()<.0015:break
		solve_wrist(side,before+error,across)
		orient_for_lap(side,lap_line,blend)
	var current:Vector3=stage.p(side+"Hand")
	var pad_now:Vector3=current.lerp(stage.p(side+"MiddleProximal"),.59)
	return {"target_m":[surface.x,surface.y,surface.z],"palm_m":[pad_now.x,pad_now.y-.009,pad_now.z],"error_m":pad_now.distance_to(pad_target)}
func update(dt:float)->Dictionary:
	sit=move_toward(sit,1. if want_seat else 0.,dt*.68)
	var support:=""
	if moving_side=="" and sit<.008 and is_zero_approx(turn_goal):
		settle_t+=dt
		var distance:=desired-travel
		if absf(distance)>.006 and settle_t>.055:
			moving_side="left" if previous_side=="right" else "right"
			var trail:Vector3=feet[moving_side]
			begin_foot=trail
			end_foot=trail
			var another:Vector3=feet["right" if moving_side=="left" else "left"]
			var forward_open:=open_stride and distance>0.
			var near_stop:=smoothstep(.055,.23,absf(desired-another.z))
			var reach:=stride_limit+.052*near_stop if forward_open else stride_limit
			var landing:=move_toward(another.z,desired,reach)
			end_foot.z=move_toward(trail.z,landing,.49 if forward_open else .36)
			step_t=0.
		elif absf(distance)<=.006 and settle_t>.08:
			for side in ["left","right"]:
				var position:Vector3=feet[side]
				if absf(position.z-desired)>.013:
					moving_side=side
					begin_foot=position
					end_foot=position
					end_foot.z=desired
					step_t=0.
					break
	var swing_height:=0.
	var support_shift:=0.
	var gait_bob:=0.
	for side in ["left","right"]:
		solver.hold_anchor[side]=feet[side]
		solver.feet[side]["toe_pitch"]=0.
		solver.feet[side]["toe_hinge"]=0.
		var age:float=solver.clock-float(heel_landing[side])
		var settle_roll:=.18 if landing_blend else .145
		if age>=0. and age<settle_roll and is_zero_approx(turn_goal):
			var pitch:float=float(heel_angle[side])*(1.-smoothstep(0. if landing_blend else .015,settle_roll,age))
			var toe:Vector3=toe_offset[side]
			var heel:=Vector3(0.,toe.y,-.077)
			solver.hold_anchor[side]+=heel-Basis(Vector3.RIGHT,pitch)*heel
			solver.feet[side]["toe_pitch"]=pitch
	if moving_side!="":
		support="right" if moving_side=="left" else "left"
		var support_foot:Vector3=feet[support]
		step_t=minf(step_period,step_t+dt)
		var unload_end:=step_period*(.11/.48)
		var q:=clampf((step_t-unload_end)/(step_period-unload_end),0.,1.)
		var ease:=smoothstep(0.,1.,q)
		var step_z:=end_foot.z-begin_foot.z
		var full_stride:=smoothstep(.025,.20,absf(step_z))
		var forward:=step_z>0.
		var controlled:=forward and landing_blend
		var lift:=lerpf(.013,.040,full_stride) if controlled else .040
		swing_height=lift*sin(PI*ease)
		swing_peak=maxf(swing_peak,swing_height)
		var step_direction:=signf(step_z)
		var pre_roll:=smoothstep(.018,unload_end,step_t)*(1.-smoothstep(0.,.43,q))
		var heel_first:=smoothstep(.55,.86,q)
		var touch_pitch:=lerpf(.046,.135,full_stride) if controlled else .155
		var push_pitch:=lerpf(.145,.26,full_stride) if controlled else .26
		var pitch:=(pre_roll*push_pitch-heel_first*touch_pitch)*step_direction
		var toe:Vector3=toe_offset[moving_side]
		var correction:=Vector3.ZERO
		if pitch>0.:
			correction=(toe-Basis(Vector3.RIGHT,pitch)*toe)*(1.-smoothstep(.12,.45,q))
		else:
			var heel:=Vector3(0.,toe.y,-.077)
			correction=(heel-Basis(Vector3.RIGHT,pitch)*heel)*smoothstep(.57,.94,q)
		solver.hold_anchor[moving_side]=begin_foot.lerp(end_foot,ease)+Vector3.UP*swing_height+correction
		support_shift=support_foot.x*.34
		solver.feet[moving_side]["toe_pitch"]=pitch
		# During forward push-off, hold the ball of the foot as the heel
		# rises. The toe swivels independently in the opposite direction
		# to the ankle, then yields gradually as the toe leaves the floor.
		if toe_hinge_enabled and step_direction>0. and pitch>0.:
			solver.feet[moving_side]["toe_hinge"]=-pitch*(1.-smoothstep(.035,.32,q))
		gait_bob=.009*sin(PI*q)
		if step_t>=step_period:
			previous_side=moving_side
			if step_direction>0.:
				heel_landing[moving_side]=solver.clock
				heel_angle[moving_side]=-touch_pitch
			last_landing_span=absf(end_foot.z-feet[support].z)
			feet[moving_side]=end_foot
			moving_side=""
			cycles+=1
			settle_t=0.
	if sit<.007 and is_zero_approx(turn_goal):
		var left:Vector3=solver.hold_anchor["left"]
		var right:Vector3=solver.hold_anchor["right"]
		var center:float=(left.z+right.z)*.5
		# The trunk travels continuously. Stance limits bound the lead/lag, rather than
		# restarting pelvis translation from every foot's interpolation.
		var distance:=desired-travel
		var cruise:=minf(speed,sqrt(2.*brake_curve*absf(distance)))
		var target_v:=signf(distance)*cruise
		walk_velocity=move_toward(walk_velocity,target_v,dt*(.87 if absf(target_v)<absf(walk_velocity) else .66))
		var next:=move_toward(travel,desired,absf(walk_velocity)*dt)
		var reach_bound:=clampf(next,center-.126,center+.126)
		travel=move_toward(travel,reach_bound,dt*(absf(walk_velocity)+.045))
		if absf(distance)<.004:walk_velocity=move_toward(walk_velocity,0.,dt*1.4)
		lateral_weight=lerpf(lateral_weight,support_shift,1.-exp(-dt*10.))
		rise_fall=lerpf(rise_fall,gait_bob,1.-exp(-dt*13.))
		var arm_goal:=clampf((left.z-right.z)/(stride_limit+.025 if open_stride else .19),-1.,1.)
		arm_phase=lerpf(arm_phase,arm_goal,1.-exp(-dt*15.))
		trunk_twist=lerpf(trunk_twist,arm_goal*.09,1.-exp(-dt*11.))
		# Let the leg lead the pelvis and let the rib cage answer a little
		# later. The shoulder target is a world-facing goal, not another
		# local correction of the same amplitude on a child bone.
		pelvis_wave=lerpf(pelvis_wave,arm_goal,1.-exp(-dt*16.))
		shoulder_wave=lerpf(shoulder_wave,pelvis_wave,1.-exp(-dt*10.))
		support_shift=lateral_weight
	if not is_zero_approx(turn_goal):
		rise_fall=lerpf(rise_fall,0.,1.-exp(-dt*9.))
		arm_phase=lerpf(arm_phase,0.,1.-exp(-dt*9.))
		trunk_twist=lerpf(trunk_twist,0.,1.-exp(-dt*9.))
		heading=move_toward(heading,turn_goal,dt*1.77)
		if turn_side=="" and not turned():
			turn_side="right" if absf(float(foot_heading["left"])-turn_goal)<.02 else "left"
			turning_from=float(foot_heading[turn_side])
			turning_foot_from=feet[turn_side]
			var raw:Vector3=solver.feet[turn_side].anchor
			turning_foot_to=turn_center+Basis(Vector3.UP,turn_goal)*Vector3(raw.x,raw.y,raw.z)
			turn_start=solver.clock
		if turn_side!="":
			var q:=clampf((solver.clock-turn_start-.065)/.44,0.,1.)
			var eased:=smoothstep(0.,1.,q)
			var other:="right" if turn_side=="left" else "left"
			var anchor:Vector3=feet[other]
			support_shift=anchor.x*.48*sin(PI*eased)
			solver.hold_anchor[turn_side]=turning_foot_from.lerp(turning_foot_to,eased)+Vector3.UP*.037*sin(PI*eased)
			solver.planted_yaw[turn_side]=lerpf(turning_from,turn_goal,eased)
			if q>=1.:
				feet[turn_side]=turning_foot_to
				foot_heading[turn_side]=turn_goal
				turn_side=""
		for side in ["left","right"]:
			solver.feet[side]["preferred_knee"]=Basis(Vector3.UP,heading)*Vector3.BACK
	var seat_easing:=smoothstep(0.,1.,sit)
	# Lower the pelvis only where the stance foot would otherwise exceed leg reach.
	var local_hip_move:Vector3=Vector3(support_shift,0.,travel)
	var needed_down:=0.
	for side in ["left","right"]:
		var leg:Dictionary=solver.feet[side]
		var base:Vector3=legs_root[side]
		var grip:Vector3=solver.hold_anchor[side]
		var vec:Vector3=base+local_hip_move-grip
		var available:float=maxf(.001,pow(float(leg.l1)+float(leg.l2)-.008,2.)-vec.x*vec.x-vec.z*vec.z)
		needed_down=maxf(needed_down,vec.y-sqrt(available))
	adaptive_down=maxf(needed_down,lerpf(adaptive_down,needed_down,1.-exp(-dt*18.)))
	var standing_height:=minf(-.008+rise_fall,-adaptive_down-.004)
	var knee_flexion_height:=lerpf(standing_height,-maxf(.06,hip_floor-seat_height-.075),seat_easing)
	var sitting_back:=-seat_depth*seat_easing
	var counterlean:=.109*seat_easing+(.085 if want_seat else .21)*sin(PI*seat_easing)
	var idx:int=stage.indices["hips"]
	var parent:int=stage.rig.get_bone_parent(idx)
	var basis:Basis=stage.rig.get_bone_global_pose(parent).basis if parent>=0 else Basis.IDENTITY
	for side in ["left","right"]:
		for part in ["UpperLeg","LowerLeg","Foot","Toes"]:
			var name:String=side+part
			if stage.indices.has(name):stage.rig.set_bone_pose_rotation(stage.indices[name],stage.neutral[name])
	stage.rig.set_bone_pose_position(idx,neutral_hip+basis.inverse()*(Vector3(support_shift,knee_flexion_height,travel)+Basis(Vector3.UP,heading)*Vector3(0.,0.,sitting_back)))
	var pelvis_turn:=trunk_twist*body_carry
	var spine_turn:=-pelvis_turn*.47
	var rib_turn:=-pelvis_turn*.92
	if torso_counter and sit<.01 and is_zero_approx(turn_goal):
		var left_is_positive:=signf(Vector3(legs_root["left"]).x-Vector3(legs_root["right"]).x)
		var walking_blend:=smoothstep(.03,.20,walk_velocity)
		var p_turn:=-left_is_positive*.113*pelvis_wave*body_carry
		var shoulder_goal:=left_is_positive*.087*shoulder_wave*body_carry
		var unwind:=shoulder_goal-p_turn
		pelvis_turn=lerpf(pelvis_turn,p_turn,walking_blend)
		spine_turn=lerpf(spine_turn,unwind*.44,walking_blend)
		rib_turn=lerpf(rib_turn,unwind*.56,walking_blend)
	pose("hips",-.12*seat_easing,support_shift*.25,true,pelvis_turn)
	pose("spine",counterlean+.047*walk_velocity/.38*(1.-seat_easing),-support_shift*.50,false,spine_turn)
	pose("chest",counterlean*.78+.008*sin(solver.clock*2.)+.025*walk_velocity/.38*(1.-seat_easing),-support_shift*.28,false,rib_turn)
	var live_swing:=smoothstep(.045,.25,absf(walk_velocity))*(1.-seat_easing) if jointed_arms else 0.
	# Upper arm leads; the elbow follows it through a damped, time-based
	# response, not the same angle or a separately clocked animation.
	elbow_phase=lerpf(elbow_phase,arm_phase,1.-exp(-dt*9.6))
	hand_phase=lerpf(hand_phase,elbow_phase,1.-exp(-dt*13.))
	# As the pace builds, let the larger stride carry the swing.
	# Keep both ends of a walk relaxed; the elbow response remains separate.
	var stride_swing:=.28+.12*live_swing if open_stride else .28
	var arms:=arm_phase*body_carry*stride_swing*(1.-.12*live_swing)
	# Neutral hand must hang outside garments on either rig handedness.
	var lateral:=Basis(Vector3.UP,heading)*Vector3.RIGHT
	var mid:Vector3=stage.p("chest")
	for side in ["left","right"]:
		var q:Vector3=stage.p(side+"UpperArm")
		var out:=signf((q-mid).dot(lateral))
		var side_sign:=1. if side=="left" else -1.
		pose(side+"UpperArm",arms*side_sign-.20*seat_easing,out*(.145+.021*seat_easing))
		var elbow_extra:=live_swing*body_carry*(-.115+.102*elbow_phase*side_sign)
		pose(side+"LowerArm",-.12-.24*seat_easing+elbow_extra,out*.019)
		if jointed_arms and live_swing>.001:
			pose(side+"Hand",.032*hand_phase*side_sign*live_swing,0.)
		else:
			var hand:Quaternion=stage.neutral[side+"Hand"]
			var skeleton:Skeleton3D=stage.rig
			skeleton.set_bone_pose_rotation(stage.indices[side+"Hand"],hand)
	var l:float=solver.plant("left")
	var r:float=solver.plant("right")
	support_error=maxf(l,r)
	var hands:=smoothstep(.20,.82,sit)
	var contact:Dictionary={}
	for side in ["left","right"]:
		contact[side]=place_hand(side,hands)
	var fingers:Dictionary=hand_pose.apply(dt,hands,absf(arms),solver.clock)
	stage.apply_constraints()
	var pos:Vector3=stage.p("hips")
	var lw:Vector3=stage.p("leftHand")
	var rw:Vector3=stage.p("rightHand")
	var le:Vector3=stage.p("leftLowerArm")
	var re:Vector3=stage.p("rightLowerArm")
	return {"hips":[pos.x,pos.y,pos.z],"feet":[stage.p("leftFoot").z,stage.p("rightFoot").z],"step_count":cycles,"landing_span_m":last_landing_span,
		"fingers":fingers,"knee_contact":contact,"hands":[[lw.x,lw.y,lw.z],[rw.x,rw.y,rw.z]],"elbows":[[le.x,le.y,le.z],[re.x,re.y,re.z]],"heel_pitch":[solver.feet["left"].get("toe_pitch",0.),solver.feet["right"].get("toe_pitch",0.)],"heading":heading,"turn_step":turn_side,"support_error_m":support_error,"swing_peak_m":swing_peak,"seat":sit,"walk_target":desired}
