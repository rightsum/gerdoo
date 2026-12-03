## Headless test runner: godot --headless --path teleop/quest-app --script res://tests/run_tests.gd
## Runs every test_* method of every res://tests/test_*.gd (each extends RefCounted). Exit code 1 on any failure.
## Runs from _initialize (the tree's root exists, so tests may add nodes to it). A script error ends a test without
## a T failure, so run_tests.sh also fails the run on any "SCRIPT ERROR" line.
extends SceneTree


func _initialize() -> void:
	var passed := 0
	var failed := 0
	var files := DirAccess.get_files_at("res://tests")
	files.sort()
	for f in files:
		if not (f.begins_with("test_") and f.ends_with(".gd")):
			continue
		var script: GDScript = load("res://tests/" + f)
		if script == null or not script.can_instantiate():
			print("FAIL could not load ", f)
			failed += 1
			continue
		var inst = script.new()
		for m in inst.get_method_list():
			var name: String = m["name"]
			if not name.begins_with("test_"):
				continue
			T.reset()
			inst.call(name)
			if T.failures.is_empty():
				passed += 1
			else:
				failed += 1
				print("FAIL %s::%s: %s" % [f, name, "; ".join(T.failures)])
	print("%d passed, %d failed" % [passed, failed])
	quit(1 if failed > 0 else 0)
