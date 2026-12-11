extends Node
# Driven by the audio output clock, never by scene time or the length of text.
var player:AudioStreamPlayer
var motor:RefCounted
var track:Array=[]
var hop:=.01
var cursor:=0.
var next_sample:=0.
var observed:Array=[]
var result:Dictionary={}
var base_dir:=""
var latency:=0.
var tail:=0.
var saw_end:=false
var expires:=0

func setup(body:RefCounted,folder:String)->void:
	motor=body
	base_dir=folder
	player=AudioStreamPlayer.new()
	add_child(player)
	player.finished.connect(func():saw_end=true)

func begin(media:Dictionary)->void:
	if active():end("replaced")
	result={"state":str(media.get("state","none"))}
	observed=[]
	cursor=0.
	next_sample=0.
	tail=0.
	saw_end=false
	if result.state!="ready":return
	var file:=str(media.get("file",""))
	var weight:Variant=media.get("weights")
	var hz:=float(media.get("hop",0.))
	if not file.begins_with("speech-") or not file.ends_with(".wav") or file!=file.get_file() or not weight is Array or weight.is_empty() or hz<.005 or hz>.050:
		result.state="unavailable"
		return
	var wav:=AudioStreamWAV.load_from_file(base_dir.path_join(file))
	if wav==null or wav.get_length()<=0. or absf(wav.get_length()-float(media.get("duration",0.)))>.025 or not motor.mouth_ready():
		result.state="unavailable"
		return
	track=weight
	hop=hz
	latency=AudioServer.get_output_latency()
	result={"state":"playing","duration":wav.get_length(),"text_sha256":str(media.get("text_sha256","")),
		"peak_weights":[0.,0.,0.,0.,0.],"latency":latency}
	expires=Time.get_ticks_msec()+int(1000.*(wav.get_length()+2.))
	player.stream=wav
	player.play()
	if not player.playing:end("unavailable")

func active()->bool:
	return result.get("state")=="playing"

func end(reason:String)->void:
	if not active():return
	player.stop()
	player.stream=null
	motor.set_mouth([])
	result.state=reason
	result["position"]=cursor
	result["end_weights"]=motor.read_mouth()
	result["end_lip_seal"]=motor.read_lip_seal()
	result["samples"]=observed
	track=[]

func tick(dt:float)->void:
	if not active():return
	if Time.get_ticks_msec()>expires:
		end("playback_timeout")
		return
	if saw_end or not player.playing:
		if not saw_end and cursor<float(result.duration)-.035:
			end("interrupted")
			return
		tail+=dt
		if tail>=latency:
			cursor=float(result.duration)
			end("completed")
			return
		cursor=maxf(cursor,float(result.duration)-latency+tail)
	else:
		cursor=clampf(player.get_playback_position()+AudioServer.get_time_since_last_mix()-latency,cursor,float(result.duration))
	var f:=cursor/hop
	var i:=clampi(int(f),0,track.size()-1)
	var j:=mini(i+1,track.size()-1)
	var w:Array=[]
	for k in range(5):
		w.append(lerpf(float(track[i][k]),float(track[j][k]),f-floorf(f)))
	motor.set_mouth(w)
	var seen:Array=motor.read_mouth()
	for k in range(5):
		result.peak_weights[k]=maxf(float(result.peak_weights[k]),float(seen[k]))
	if cursor>=next_sample:
		next_sample=cursor+maxf(.025,float(result.duration)/200.)
		var reported:Array=seen.map(func(x:float)->float:return snappedf(x,.001))
		observed.append({"t":snappedf(cursor,.001),"weights":reported})
