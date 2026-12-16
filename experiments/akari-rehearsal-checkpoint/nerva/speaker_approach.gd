extends RefCounted
## A durable person-goal, not a step count or route. Re-read the same
## observed person from the new position before each physical transfer.
const SupportStep=preload("res://nerva/support_step.gd")
const CLOSE:=.60
const LIMIT:=25.

var actor:Node3D
var whole:RefCounted
var motor:RefCounted
var person:=""
var status:="working"
var guard:=""
var elapsed:=0.
var settle:=0.
var start:=Vector3.ZERO
var initial_range:=-1.
var current_range:=-1.
var visible:=false
var current:RefCounted
var sole_zero:Dictionary={}
var step_frames:Array=[]
var sample:Dictionary={}
var samples:Array=[]
var step_origin:=Vector3.ZERO
var step_basis:=Basis.IDENTITY
var clock:=0.
var due:=0.
var stop_reason:=""
var voluntary_stop:=false

func request_stop()->void:
	# Never undo a completed protective stop. Finish the current support transfer
	# through the same brake used for an interlock, without starting another step.
	if running():voluntary_stop=true

func _init(s:Node3D,w:RefCounted,m:RefCounted,id:String)->void:
	actor=s
	whole=w
	motor=m
	person=id
	start=actor.avatar.global_position

func running()->bool:
	return status=="working"

func transferring()->bool:
	return current!=null and current.running()

func tick(dt:float, observed:Dictionary, space:Callable, enabled:bool)->void:
	if not running():return
	elapsed+=dt
	if not enabled:
		guard="body_off"
		status="stopped"
		return
	visible=observed.get("id")==person and observed.get("position") is Vector3
	var horizontal:=Vector3.ZERO
	if visible:
		horizontal=observed.position-actor.avatar.global_position
		horizontal.y=0.
		current_range=horizontal.length()
		if initial_range<0.:initial_range=current_range
	if not visible or elapsed>LIMIT or voluntary_stop:
		stop_reason="speaker_lost" if not visible else ("motion_deadline" if elapsed>LIMIT else "purpose_revised_at_support")
		if current==null:
			status=stop_reason
			return
		current.protect("occupied" if not visible else "control_timeout")
	if current!=null:
		clock+=dt
		if visible and current_range<.51:current.protect("occupied")
		current.tick(dt,sample,space,enabled)
		if clock>=due:
			var row:Dictionary=whole.step_probe(sole_zero,step_origin,step_basis,clock)
			if not row.is_empty():step_frames.append(row)
			sample=row
			due=clock+.075
		if current.running():return
		if not current.guard.is_empty():guard=current.guard
		if not current.settled():
			status=stop_reason if not stop_reason.is_empty() else (current.reason if not current.reason.is_empty() else "step_not_settled")
			return
		var last:Dictionary=whole.step_probe(sole_zero,step_origin,step_basis,clock)
		samples.append({"controller":"active","guard":"","controller_reason":"",
			"frames":step_frames,"retained":last,"direction":"forward"})
		current=null
		return
	if current_range>=.54 and current_range<=.66:
		settle+=dt
		if settle>=.30:
			status="already_near" if samples.is_empty() else "arrived"
		return
	settle=0.
	if current_range<.54:
		status="speaker_inside_safe_distance"
		return
	var heading:=horizontal.normalized()
	step_basis=Basis(Vector3.UP,atan2(heading.x,heading.z))
	step_origin=whole.point("hips")
	sole_zero={}
	clock=0.
	due=.075
	sample=whole.step_probe(sole_zero,step_origin,step_basis,0.)
	if sample.is_empty():
		status="floor_unobserved"
		return
	step_frames=[sample]
	current=SupportStep.new(actor,whole,motor)
	current.start({"count":1,"direction":"forward"},sample,space,heading,2.*(current_range-CLOSE))
	if not current.running():
		status=current.reason if not current.reason.is_empty() else "no_safe_progress"

func receipt()->Dictionary:
	var net:Vector3=actor.avatar.global_position-start
	return {"target":person,"state":status,"guard":guard,"visible":visible,"start_range_m":initial_range,
		"final_range_m":current_range,"settled_s":settle,"body_net_m":[net.x,net.z],"steps":samples}
