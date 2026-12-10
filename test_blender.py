"""Focused regression checks; run with Blender --background --factory-startup --python."""

import importlib.util
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import bpy
from mathutils import Matrix, Quaternion, Vector

source = Path(__file__).resolve().with_name("__init__.py")
spec = importlib.util.spec_from_file_location("ue_viewport_fly", source)
fly = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fly
spec.loader.exec_module(fly)


def event(event_type, value="PRESS", **extras):
    return SimpleNamespace(type=event_type, value=value, mouse_x=100, mouse_y=100, **extras)


fly.register()
assert any(item.idname == "view3d.ue_viewport_fly"
           for keymap in bpy.context.window_manager.keyconfigs.addon.keymaps
           for item in keymap.keymap_items)
object_keymap = bpy.context.window_manager.keyconfigs.addon.keymaps["Object Mode"]
assert object_keymap.space_type == "EMPTY"
assert object_keymap.keymap_items[0].idname == "view3d.ue_viewport_fly"

identity = Quaternion((1.0, 0.0, 0.0, 0.0))
assert (fly.movement_vector(identity, {"W"}) - Vector((0, 0, -1))).length < 1e-6
assert (fly.movement_vector(identity, {"A"}) - Vector((-1, 0, 0))).length < 1e-6
assert (fly.movement_vector(identity, {"D", "E"}) - Vector((2**-0.5, 0, 2**-0.5))).length < 1e-6
assert fly.movement_vector(identity, {"W", "S"}).length == 0
assert (fly.rotate_view(identity, 20, 10, 0.0025) - identity).magnitude > 0

window = bpy.context.window
area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
with bpy.context.temp_override(window=window, area=area, region=region):
    assert fly.VIEW3D_OT_ue_viewport_fly.poll(bpy.context)
    prefs = SimpleNamespace(enabled=True)
    keymap_count = sum(len(km.keymap_items) for km in bpy.context.window_manager.keyconfigs.addon.keymaps)
    header_calls = []
    header = SimpleNamespace(layout=SimpleNamespace(operator=lambda *args, **kwargs: header_calls.append((args, kwargs))))
    with patch.object(fly, "settings", return_value=prefs):
        fly.draw_header(header, bpy.context)
        assert header_calls[-1][1] == {"text": "Fly", "depress": True}
        assert fly.VIEW3D_OT_ue_viewport_fly_toggle.execute(SimpleNamespace(), bpy.context) == {"FINISHED"}
        assert prefs.enabled is False
        assert not fly.VIEW3D_OT_ue_viewport_fly.poll(bpy.context)
        fly.draw_header(header, bpy.context)
        assert header_calls[-1][1] == {"text": "Fly", "depress": False}
        assert fly.VIEW3D_OT_ue_viewport_fly_toggle.execute(SimpleNamespace(), bpy.context) == {"FINISHED"}
        assert fly.VIEW3D_OT_ue_viewport_fly.poll(bpy.context)
    assert sum(len(km.keymap_items) for km in bpy.context.window_manager.keyconfigs.addon.keymaps) == keymap_count
    assert bpy.context.region_data == area.spaces.active.region_3d
    assert fly.context_menu_name(bpy.context) == "VIEW3D_MT_object_context_menu"
    rv3d = area.spaces.active.region_3d
    old_perspective = rv3d.view_perspective
    old_lock = rv3d.lock_rotation
    rv3d.view_perspective = "ORTHO"
    assert fly.VIEW3D_OT_ue_viewport_fly.poll(bpy.context)
    assert fly.enter_free_perspective(rv3d) == old_lock
    assert rv3d.view_perspective == "PERSP"
    rv3d.view_perspective = old_perspective
    rv3d.lock_rotation = old_lock
    camera_matrix = Matrix.Translation(Vector((4, 5, 6)))
    fake_camera = SimpleNamespace(matrix_world=camera_matrix)
    fake_view = SimpleNamespace(view_perspective="CAMERA", lock_rotation=True,
                                view_rotation=identity.copy(), view_location=Vector((0, 0, 0)),
                                view_distance=10.0)
    assert fly.enter_free_perspective(fake_view, fake_camera) is True
    assert fake_view.view_perspective == "PERSP" and not fake_view.lock_rotation
    assert (fake_view.view_location + fake_view.view_rotation @ Vector((0, 0, 10)) - Vector((4, 5, 6))).length < 1e-6
    assert camera_matrix.translation == Vector((4, 5, 6))
    assert fly.context_menu_name(SimpleNamespace(mode="SCULPT")) == "VIEW3D_PT_sculpt_context_menu"
    assert fly.context_menu_name(SimpleNamespace(mode="EDIT_GREASE_PENCIL")) == "VIEW3D_MT_greasepencil_edit_context_menu"
    stationary = SimpleNamespace(_moved=False, _rv3d=SimpleNamespace(view_perspective="CAMERA"))
    stationary._finish = lambda context, show_menu=False: {"MENU"} if show_menu else {"FINISHED"}
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(stationary, bpy.context,
                                               event("RIGHTMOUSE", "RELEASE")) == {"MENU"}
    assert stationary._rv3d.view_perspective == "CAMERA"
    eye_before = rv3d.view_location + rv3d.view_rotation @ Vector((0, 0, rv3d.view_distance))
    fly.look_in_place(rv3d, 20, 10, 0.0025)
    eye_after = rv3d.view_location + rv3d.view_rotation @ Vector((0, 0, rv3d.view_distance))
    assert (eye_after - eye_before).length < 1e-5
    warped = []
    look_op = SimpleNamespace(_rv3d=rv3d, _held=set(), _moved=False,
                              _start_mouse=(100, 100), _last_mouse=(100, 100),
                              _center=(200, 200), _bounds=(0, 0, 400, 400),
                              _ignore_warp=False,
                              _window=SimpleNamespace(cursor_warp=lambda x, y: warped.append((x, y))))
    look_op._start_flight = lambda context: True
    look_op._pilot_camera = None
    look_event = event("MOUSEMOVE")
    look_event.mouse_x = 120
    look_event.mouse_y = 110
    eye_before = rv3d.view_location + rv3d.view_rotation @ Vector((0, 0, rv3d.view_distance))
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(look_op, bpy.context, look_event) == {"RUNNING_MODAL"}
    eye_after = rv3d.view_location + rv3d.view_rotation @ Vector((0, 0, rv3d.view_distance))
    assert (eye_after - eye_before).length < 1e-5
    assert warped == []  # Ordinary motion does not recenter.
    edge_event = event("MOUSEMOVE")
    edge_event.mouse_x = 390
    edge_event.mouse_y = 110
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(look_op, bpy.context, edge_event) == {"RUNNING_MODAL"}
    assert warped == [(200, 200)]
    rotation_after_edge = rv3d.view_rotation.copy()
    warp_event = event("MOUSEMOVE")
    warp_event.mouse_x = 200
    warp_event.mouse_y = 200
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(look_op, bpy.context, warp_event) == {"RUNNING_MODAL"}
    assert (rv3d.view_rotation - rotation_after_edge).magnitude < 1e-6
    op = SimpleNamespace(_rv3d=rv3d, _held=set(), _last_tick=0.0,
                         _speed_scale=1.0,
                         _timer=bpy.context.window_manager.event_timer_add(1 / 60, window=window),
                         _flight_started=False, _original_lock_rotation=rv3d.lock_rotation,
                         _closed=False, _cursor_hidden=False, _pilot_camera=None)
    op._start_flight = lambda context: (setattr(op, "_flight_started", True) or True)
    op._finish = lambda context, show_menu=False, revert_pilot=False: fly.VIEW3D_OT_ue_viewport_fly._finish(
        op, context, show_menu, revert_pilot)
    start_location = rv3d.view_location.copy()
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(op, bpy.context, event("W")) == {"RUNNING_MODAL"}
    op._last_tick -= 0.05
    timer_event = event("TIMER")  # Real Blender Event has no .timer member.
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(op, bpy.context, timer_event) == {"PASS_THROUGH"}
    assert (area.spaces.active.region_3d.view_location - start_location).length > 0
    after_tick = rv3d.view_location.copy()
    op._last_tick = time.monotonic()
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(op, bpy.context, timer_event) == {"PASS_THROUGH"}
    assert (rv3d.view_location - after_tick).length == 0
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(op, bpy.context, event("W", "RELEASE")) == {"RUNNING_MODAL"}
    op._moved = True
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(op, bpy.context, event("RIGHTMOUSE", "RELEASE")) == {"FINISHED"}
    assert op._timer is None
    assert op._finish(bpy.context) == {"FINISHED"}
    assert not op._held

    # Elapsed-time movement should cover the same one-second distance at
    # either timer cadence, including the new 120 Hz target.
    baseline = rv3d.view_location.copy()
    distances = []
    for hz in (60, 120):
        rv3d.view_location = baseline.copy()
        ticking = SimpleNamespace(_rv3d=rv3d, _held={"W"}, _last_tick=0.0,
                                  _speed_scale=1.0, _timer=object(), _pilot_camera=None)
        clock = [0.0]
        with patch.object(fly.time, "monotonic", side_effect=lambda: clock[0]):
            for _ in range(hz):
                clock[0] += 1.0 / hz
                assert fly.VIEW3D_OT_ue_viewport_fly.modal(
                    ticking, bpy.context, event("TIMER")) == {"PASS_THROUGH"}
        distances.append((rv3d.view_location - baseline).length)
    assert abs(distances[0] - distances[1]) < 1e-4
    assert abs(distances[1] - 5.0) < 1e-4

    cursor_calls = []
    cursor_window = SimpleNamespace(
        cursor_modal_set=lambda cursor: cursor_calls.append(("hide", cursor)),
        cursor_modal_restore=lambda: cursor_calls.append(("restore",)),
    )
    cursor_op = SimpleNamespace(
        _rv3d=rv3d, _camera=None, _flight_started=False, _cursor_hidden=False,
        _pilot_requested=False, _pilot_camera=None,
        _original_lock_rotation=rv3d.lock_rotation, _closed=False, _window=cursor_window,
        _timer=bpy.context.window_manager.event_timer_add(1 / 120, window=window),
        _moved=True,
    )
    cursor_op._finish = lambda context, show_menu=False, revert_pilot=False: fly.VIEW3D_OT_ue_viewport_fly._finish(
        cursor_op, context, show_menu, revert_pilot)
    fly.VIEW3D_OT_ue_viewport_fly._start_flight(cursor_op, bpy.context)
    fly.VIEW3D_OT_ue_viewport_fly._start_flight(cursor_op, bpy.context)
    assert cursor_calls == [("hide", "NONE")]
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(cursor_op, bpy.context,
                                               event("RIGHTMOUSE", "RELEASE")) == {"FINISHED"}
    fly.VIEW3D_OT_ue_viewport_fly.cancel(cursor_op, bpy.context)
    assert cursor_calls == [("hide", "NONE"), ("restore",)]

    stationary_cursor = SimpleNamespace(
        _rv3d=rv3d, _flight_started=False, _cursor_hidden=False,
        _pilot_camera=None,
        _closed=False, _window=cursor_window,
        _timer=bpy.context.window_manager.event_timer_add(1 / 120, window=window),
    )
    assert fly.VIEW3D_OT_ue_viewport_fly._finish(stationary_cursor, bpy.context) == {"FINISHED"}
    assert cursor_calls == [("hide", "NONE"), ("restore",)]
    for cancel_event in ("ESC", "WINDOW_DEACTIVATE"):
        exit_op = SimpleNamespace(
            _rv3d=rv3d, _camera=None, _flight_started=False, _cursor_hidden=False,
            _pilot_requested=False, _pilot_camera=None,
            _original_lock_rotation=rv3d.lock_rotation, _closed=False,
            _window=cursor_window,
            _timer=bpy.context.window_manager.event_timer_add(1 / 120, window=window),
        )
        exit_op._finish = lambda context, show_menu=False, revert_pilot=False, operator=exit_op: (
            fly.VIEW3D_OT_ue_viewport_fly._finish(operator, context, show_menu, revert_pilot))
        fly.VIEW3D_OT_ue_viewport_fly._start_flight(exit_op, bpy.context)
        assert fly.VIEW3D_OT_ue_viewport_fly.modal(exit_op, bpy.context,
                                                   event(cancel_event)) == {"FINISHED"}
    assert cursor_calls.count(("hide", "NONE")) == 3
    assert cursor_calls.count(("restore",)) == 3

fly.unregister()
print("UE_VIEWPORT_FLY_TEST_OK")
