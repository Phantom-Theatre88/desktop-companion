extends Node3D

var rig: Skeleton3D
var avatar: Node3D
var indices := {}
var rests := {}
var rows: Array = []
var result := []
var outs := ""
var cursor := 0
var seconds := 0.0
var running := false
var info: Label

func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 2:
		push_error("Director must provide a plan and result path")
		get_tree().quit(2)
		return
	var raw: Variant = JSON.parse_string(FileAccess.get_file_as_string(args[0]))
	if not raw is Array or raw.is_empty():
		get_tree().quit(2)
		return
	rows = raw
	outs = args[1]
	if not load_body():
		get_tree().quit(3)
		return
	if DisplayServer.get_name() == "headless":
		run_batch()
		return
	setup_view()

func load_body() -> bool:
	var path := "res://assets/pixiv-baseline.vrm"
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var bytes := FileAccess.get_file_as_bytes(path)
	if doc.append_from_buffer(bytes, "", state) != OK:
		return false
	var length := bytes.decode_u32(12)
	var header: Dictionary = JSON.parse_string(bytes.slice(20, 20 + length).get_string_from_utf8())
	var bones: Dictionary = header.extensions.VRMC_vrm.humanoid.humanBones
	avatar = doc.generate_scene(state)
	add_child(avatar)
	var rigs := avatar.find_children("*", "Skeleton3D", true, false)
	if rigs.size() != 1:
		return false
	rig = rigs[0]
	for key in bones:
		var idx := rig.find_bone(str(header.nodes[bones[key].node].name))
		if idx < 0:
			return false
		indices[key] = idx
		rests[key] = rig.get_bone_pose_rotation(idx)
	print("VRM_HUMANOID_MAPPED=", indices.size())
	return true

func reset_body() -> void:
	for key in indices:
		rig.set_bone_pose_rotation(indices[key], rests[key])

func turn(key: String, x: float, y: float, z: float) -> void:
	var base: Quaternion = rests[key]
	rig.set_bone_pose_rotation(indices[key], base * Quaternion.from_euler(Vector3(x,y,z)))

func apply_pose(row: Dictionary, phase: float) -> void:
	var enabled: Dictionary = row.enabled
	if not enabled.body or not enabled.nerva:
		return
	var t := clampf(phase, 0.0, 1.0)
	var ease := t * t * (3.0 - 2.0 * t)
	var intent := str(row.intent)
	var k := float(row.strength) * ease
	var side := float(row.side)
	var scan := k if intent == "scan" else 0.0
	var tired := k if intent in ["drowsy", "sleep"] else 0.0
	var idle := 0.012 * sin(t * TAU * 2.0)
	turn("leftUpperArm", 0, 0, -1.08 * ease)
	turn("rightUpperArm", 0, 0, 1.08 * ease)
	turn("chest", -tired * 0.14 + idle, scan * side * 0.12, 0)
	turn("spine", -tired * 0.06, scan * side * 0.05, 0)
	turn("neck", tired * 0.12, scan * side * 0.17, 0)
	turn("head", tired * 0.20, scan * side * 0.30, 0)
	turn("leftEye", 0, scan * side * 0.16, 0)
	turn("rightEye", 0, scan * side * 0.16, 0)
	turn("hips", 0, 0, scan * side * 0.018)
	turn("leftUpperLeg", 0, 0, -scan * side * 0.012)
	turn("rightUpperLeg", 0, 0, -scan * side * 0.012)

func run_batch() -> void:
	var file := FileAccess.open(outs, FileAccess.WRITE)
	if file == null:
		get_tree().quit(4)
		return
	for row in rows:
		reset_body()
		apply_pose(row,1.0)
		var measurements := {}
		for key in ["head", "spine", "hips", "leftUpperArm", "rightUpperArm", "leftFoot", "rightFoot"]:
			var transform := rig.get_bone_global_pose(indices[key])
			var p := (rig.global_transform * transform).origin
			var q := rig.get_bone_pose_rotation(indices[key])
			measurements[key] = {"position": [p.x,p.y,p.z], "local_rotation": [q.x,q.y,q.z,q.w]}
		file.store_line(JSON.stringify({"id": row.id,"intent":row.intent,"body_applied":row.enabled.nerva and row.enabled.body,"pose": measurements if row.enabled.body else null}))
	file.close()
	print("STAGE_COMPLETED=", rows.size())
	get_tree().quit()

func setup_view() -> void:
	var world_env := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("#151a24")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("#cfddff")
	env.ambient_light_energy = 0.8
	world_env.environment = env
	add_child(world_env)
	var floor_plane := MeshInstance3D.new()
	var mesh := PlaneMesh.new()
	mesh.size = Vector2(12,12)
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color("#252e3c")
	mesh.material = mat
	floor_plane.mesh = mesh
	add_child(floor_plane)
	var camera := Camera3D.new()
	add_child(camera)
	camera.position = Vector3(0,1.1,4.0)
	camera.look_at(Vector3(0,0.9,0))
	camera.fov = 36
	var lamp := DirectionalLight3D.new()
	add_child(lamp)
	lamp.rotation_degrees = Vector3(-35,-25,10)
	lamp.light_energy = 1.4
	var canvas := CanvasLayer.new()
	add_child(canvas)
	var p := PanelContainer.new()
	p.position = Vector2(18,18)
	canvas.add_child(p)
	var col := VBoxContainer.new()
	p.add_child(col)
	info = Label.new()
	col.add_child(info)
	add_button(col, "再生／一時停止", func(): running = not running)
	add_button(col, "次の試行", func(): cursor = (cursor + 1) % rows.size(); show_case())
	add_button(col, "前の試行", func(): cursor = (cursor + rows.size() - 1) % rows.size(); show_case())
	add_button(col, "正面／斜め", func():
		camera.position.x = 2.3 if is_zero_approx(camera.position.x) else 0.0
		camera.look_at(Vector3(0,0.9,0)))
	show_case()

func add_button(parent: Control, label: String, cb: Callable) -> void:
	var b := Button.new()
	b.text = label
	parent.add_child(b)
	b.pressed.connect(cb)

func show_case() -> void:
	seconds = 0
	reset_body()
	var row: Dictionary = rows[cursor]
	avatar.visible = row.enabled.body
	info.text = "AKARI ｜ ローカル稽古場\n開発試作・pixiv 全身仮義体\n\n試行 %d / %d ｜ %s\nGhost %s ｜ NERVA %s ｜ 義体 %s\nGhostの選択：%s\n\n合格判定・学習ではありません" % [cursor+1,rows.size(),row.scene, flag(row.enabled.ghost),flag(row.enabled.nerva),flag(row.enabled.body),row.intent]

func flag(x: bool) -> String:
	return "ON" if x else "OFF"

func _process(delta: float) -> void:
	if not running or info == null:
		return
	seconds += delta
	apply_pose(rows[cursor],seconds)
	if seconds >= 1.5:
		cursor = (cursor + 1) % rows.size()
		show_case()

