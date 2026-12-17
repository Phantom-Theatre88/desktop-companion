extends RefCounted
## Directed geometric goal servo. No gait driver, stored trajectory, clip,
## destination, or substitution of Brain/Ghost intent. State changes require
## measured support/clearance; an independent witness scores the result.
const SIDES:=["left","right"]
const SUPPORT_TOL:=.010
const MIN_CLEAR:=.025
const MAX_TIME:=5.0

var stage:Node3D
var whole:RefCounted
var motor:RefCounted
var frame:=Basis.IDENTITY
var origin:=Vector3.ZERO
var root_goal:=Vector3.ZERO
var root_position:=Vector3.ZERO
var swing_goal:=Vector3.ZERO
var swing_position:=Vector3.ZERO
var targets:Dictionary={}
var initial:Dictionary={}
var floor_initial:Dictionary={}
var support_xz:=Vector2.ZERO
var release_height:=0.
var motion:Dictionary={}
var direction:=Vector3.ZERO
var phase:=""
var controller:="unavailable"
var guard:=""
var reason:=""
var elapsed:=0.
var rejected_age:=0.
var support_confirm_s:=0.
var support_observed_s:=0.
var learned_contact_prior:Dictionary={}
var foot_space:Callable

func reference_receipt()->Dictionary:
	return learned_contact_prior.duplicate()

func load_contact_prior()->void:
	var path:="res://nerva/step02-motor-reference.json"
	if not FileAccess.file_exists(path):return
	var parsed:Variant=JSON.parse_string(FileAccess.get_file_as_string(path))
	if not parsed is Dictionary or parsed.get("version")!=1 or parsed.get("provenance")!="trained_policy_measured":return
	var rolls:Variant=parsed.get("runs",[])
	if not rolls is Array or rolls.size()<4:return
	var verified_runs:=0
	for trial in rolls:
		if trial is Dictionary and trial.get("fell",true)==false and float(trial.get("sample_s",0.))>=5.:
			verified_runs+=1
	if verified_runs<4 or int(parsed.get("n_alternate",0))<10:return
	var halfcycle:=float(parsed.get("halfcycle_median_s",-1.))
	if not is_finite(halfcycle) or halfcycle<.12 or halfcycle>.85:return
	# Use the measured trained step-to-step interval only as a contact
	# confirmation prior. Never impose a teacher's raw stride or pose sequence
	# on a differently rigged body, and never skip AKARI's own sensors.
	support_confirm_s=halfcycle
	learned_contact_prior={"source":str(parsed.get("source","")),"source_sha256":str(parsed.get("source_sha256","")),
		"measured_contact_check_s":support_confirm_s,"teacher_trials":verified_runs,"role":"phase_confirmation_prior_not_replay"}


func _init(s:Node3D,w:RefCounted,m:RefCounted)->void:
	stage=s
	whole=w
	motor=m
	load_contact_prior()

func on_floor(frame_sample:Dictionary, side:String)->bool:
	var gaps:Array=frame_sample.get(side,{}).get("gaps",[])
	return gaps.size()==3 and minf(float(gaps[0]),minf(float(gaps[1]),float(gaps[2])))<=.012 and minf(float(gaps[0]),minf(float(gaps[1]),float(gaps[2])))>=-.010

func clearance(frame_sample:Dictionary,side:String)->float:
	var g:Array=frame_sample.get(side,{}).get("gaps",[])
	if g.size()!=3:return -1.
	return minf(float(g[0]),minf(float(g[1]),float(g[2])))

func floor_height(a:Vector3)->float:
	var hit:Dictionary=whole.floor_below(a)
	return float(hit.position.y) if hit.has("position") else INF

func leg_length(side:String)->float:
	return whole.point(side+"UpperLeg").distance_to(whole.point(side+"LowerLeg"))+whole.point(side+"LowerLeg").distance_to(whole.point(side+"Foot"))

func reach_slack(side:String, feet:Vector3, root:Vector3, max_len:float)->float:
	var hip:Vector3=whole.point(side+"UpperLeg")+(root-origin)
	return max_len-(feet-hip).length()

func start(goal:Dictionary,start_sample:Dictionary,valid_space:Callable, observed_direction:=Vector3.ZERO, range_limit:=INF, verified_foot_space:=Callable())->void:
	foot_space=verified_foot_space
	if goal.get("count")!=1 or not goal.get("direction") in ["forward","back"]:return
	if not on_floor(start_sample,"left") or not on_floor(start_sample,"right") or motor.swing_side!="":
		reason="initial_support_not_verified"
		return
	frame=stage.avatar.global_basis.orthonormalized()
	origin=stage.avatar.global_position
	root_position=origin
	direction=frame.z*(1. if goal["direction"]=="forward" else -1.)
	if observed_direction.length_squared()>.01:
		direction=Vector3(observed_direction.x,0.,observed_direction.z).normalized()
		frame=Basis(Vector3.UP,atan2(direction.x,direction.z))
	var max_len:Dictionary={}
	for side in SIDES:
		var ankle:Vector3=whole.point(side+"Foot")
		var height:=floor_height(ankle)
		if not is_finite(height):
			reason="initial_floor_unseen"
			return
		initial[side]=ankle
		targets[side]=ankle
		floor_initial[side]=height
		max_len[side]=leg_length(side)
	var body:Vector3=whole.point("hips")
	var limited:=minf(float(max_len.left),float(max_len.right))
	if not is_finite(limited) or limited<.30 or limited>1.30:
		reason="unsupported_rig_scale"
		return
	var span:=minf(clampf(.17*limited,.085,.145),range_limit)
	release_height=clampf(.067*limited,.039,.062)
	var best:=-INF
	var attempted_checks:Array=[]
	for support in SIDES:
		var swing:="right" if support=="left" else "left"
		var side_shift:float=(Vector3(initial[support])-body).dot(frame.x)
		# Body translation is determined from current support geometry, not
		# scripted left/right. Leave a small reach margin on the supporting knee.
		var under:=origin+frame.x*clampf(side_shift,-.115,.115)-Vector3.UP*.024
		var fixed_toe:Vector3=whole.point(support+"Toes")
		var side_residual:float=absf((fixed_toe-(body+under-origin)).dot(frame.x))
		var under_clear:bool=valid_space.call(under)
		if side_residual>.038 or not under_clear:
			attempted_checks.append({"foot":support,"lateral_residual_m":side_residual,"under_clear":under_clear})
			continue
		var length:=span
		while length>=.061:
			var land:Vector3=initial[swing]+direction*length
			var ground:=floor_height(land)
			if not is_finite(ground) or absf(ground-float(floor_initial[swing]))>.018:
				attempted_checks.append({"foot":support,"length_m":length,"landing_floor_gap":ground if is_finite(ground) else "unknown"})
				length-=.017
				continue
			land.y+=ground-float(floor_initial[swing])
			var above:=land+Vector3.UP*release_height
			var end:=origin+direction*(.51*length)
			var slack:=minf(
				minf(reach_slack(support,initial[support],under,max_len[support]),reach_slack(swing,above,under,max_len[swing])),
				minf(reach_slack(support,initial[support],end,max_len[support]),reach_slack(swing,land,end,max_len[swing])))
			var foot_initial:=Vector3(initial[swing])
			var toe_offset:Vector3=whole.point(swing+"Toes")-foot_initial
			var foot_ok:bool
			if foot_space.is_valid():
				foot_ok=foot_space.call(foot_initial,above,toe_offset) and foot_space.call(above,land,toe_offset)
			else:
				foot_ok=valid_space.call(land) and valid_space.call(above) and valid_space.call(foot_initial.lerp(land,.5))
			var path_ok:bool=(foot_ok and valid_space.call(end) and valid_space.call(origin.lerp(end,.5)))
			attempted_checks.append({"foot":support,"length_m":length,"slack_m":slack,"path_clear":path_ok,"foot_clear":foot_ok,
				"root_end_clear":valid_space.call(end),"root_mid_clear":valid_space.call(origin.lerp(end,.5)),
				"foot_start":str(foot_initial),"foot_land":str(land),"foot_top":str(above)})
			if slack>=-.0002 and path_ok:
				var score:float=length*.9+slack*.35-absf(side_shift)*.24
				if score>best:
					best=score
					motion={"support":support,"swing":swing,"align":under,"landing":land,"end":end,"reach_margin":slack}
			length-=.017
	if motion.is_empty():
		print("AKARI_STEP02_CONSTRAINTS "+JSON.stringify(attempted_checks))
		reason="no_reachable_supported_landing"
		return
	var toe:Vector3=whole.point(str(motion.support)+"Toes")
	support_xz=Vector2(toe.x,toe.z)
	swing_position=initial[motion.swing]
	controller="active"
	phase="support"

func running()->bool:
	return phase!="" and phase!="settled"

func settled()->bool:
	return phase=="settled" and guard.is_empty() and reason.is_empty()

func seek(current:Vector3,wanted:Vector3,max_speed:float,dt:float)->Vector3:
	var delta:=wanted-current
	return current+delta.limit_length(minf(max_speed,delta.length()*16.)*dt)

func protect(reason_code:String)->void:
	if not running() or phase=="brake":return
	guard="body_protection" if reason_code=="occupied" else ("body_off" if reason_code=="body_off" else "")
	reason=reason_code
	phase="brake"

func tick(dt:float,last:Dictionary,space:Callable,enabled:bool)->void:
	if not running():return
	elapsed+=dt
	if not enabled:
		guard="body_off"
		reason="body_off"
		phase="settled"
		return
	if elapsed>MAX_TIME and phase!="brake":protect("control_timeout")
	var support:String=motion.support
	var swing:String=motion.swing
	var toe:Vector3=whole.point(support+"Toes")
	if phase in ["release","advance","lower"] and (
			not on_floor(last,support) or Vector2(toe.x,toe.z).distance_to(support_xz)>SUPPORT_TOL):
		protect("support_not_retained")
	var next_phase:=phase
	match phase:
		"support":
			root_goal=motion.align
			swing_goal=initial[swing]
			if root_position.distance_to(root_goal)<.003 and on_floor(last,support):
				support_observed_s+=dt
				if support_observed_s>=support_confirm_s:next_phase="release"
			else:support_observed_s=0.
		"release":
			root_goal=motion.align
			swing_goal=Vector3(initial[swing])+Vector3.UP*release_height
			if clearance(last,swing)>=MIN_CLEAR+.004 and swing_position.distance_to(swing_goal)<.004:
				next_phase="advance"
		"advance":
			root_goal=motion.align
			swing_goal=Vector3(motion.landing)+Vector3.UP*release_height
			if swing_position.distance_to(swing_goal)<.004 and clearance(last,swing)>=MIN_CLEAR:
				next_phase="lower"
		"lower":
			root_goal=motion.align
			swing_goal=motion.landing
			if swing_position.distance_to(swing_goal)<.002 and on_floor(last,swing):
				next_phase="balance"
		"balance":
			root_goal=motion.end
			swing_goal=motion.landing
			if root_position.distance_to(root_goal)<.002 and on_floor(last,swing) and on_floor(last,support):
				next_phase="settled"
		"brake":
			# Keep horizontal position while lowering the raised foot over
			# already sampled floor. Never declare the directed goal achieved.
			root_goal=root_position
			swing_goal=swing_position
			var below:=floor_height(swing_position)
			if is_finite(below):
				swing_goal.y=below+float(Vector3(initial[swing]).y-floor_initial[swing])
			rejected_age+=dt
			if on_floor(last,swing) or rejected_age>.65:
				next_phase="settled"
	var root_next:=seek(root_position,root_goal,.25,dt)
	var foot_next:=seek(swing_position,swing_goal,.30,dt)
	var foot_ok:bool=foot_space.call(swing_position,foot_next,whole.point(swing+"Toes")-whole.point(swing+"Foot")) if foot_space.is_valid() else space.call(foot_next)
	if phase!="brake" and (not space.call(root_next) or not foot_ok):
		protect("occupied")
		return
	root_position=root_next
	swing_position=foot_next
	stage.avatar.global_position=root_position
	targets[swing]=swing_position
	var error:=0.
	for side in SIDES:
		motor.hold_anchor[side]=stage.rig.to_local(targets[side])
		error=maxf(error,float(motor.plant(side)))
	stage.apply_constraints()
	if error>.009 and phase!="brake":
		protect("unreachable_during_motion")
	else:
		phase=next_phase
