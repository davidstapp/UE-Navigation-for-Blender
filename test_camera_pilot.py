"""Camera-pilot regression; run in isolated Blender --background --factory-startup."""

import importlib.util
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import bpy
from mathutils import Vector

source = Path(__file__).resolve().with_name("__init__.py")
spec = importlib.util.spec_from_file_location("ue_viewport_fly", source)
fly = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fly
spec.loader.exec_module(fly)


def event(kind, value="PRESS", x=100, y=100):
    return SimpleNamespace(type=kind, value=value, mouse_x=x, mouse_y=y)


fly.register()
window = bpy.context.window
area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
with bpy.context.temp_override(window=window, area=area, region=region):
    scene = bpy.context.scene
    space = area.spaces.active
    rv3d = bpy.context.region_data
    camera = scene.camera
    other = bpy.data.objects.new("LocalPilotCamera", bpy.data.cameras.new("LocalPilotData"))
    scene.collection.objects.link(other)
    assert fly.target_camera(SimpleNamespace(use_local_camera=False, camera=other), scene) == camera
    assert fly.target_camera(SimpleNamespace(use_local_camera=True, camera=other), scene) == other
    assert fly.target_camera(SimpleNamespace(use_local_camera=True, camera=None), scene) == camera

    parent = bpy.data.objects.new("PilotParent", None)
    scene.collection.objects.link(parent)
    parent.location = (2.0, 3.0, 1.0)
    parent.rotation_euler.z = 0.4
    camera.parent = parent
    bpy.context.view_layer.update()
    original_basis = camera.matrix_basis.copy()
    original_world = camera.matrix_world.copy()
    original_projection = camera.data.type
    original_lens = camera.data.lens
    space.lock_camera = False
    rv3d.view_perspective = "CAMERA"
    assert fly.should_pilot_camera(rv3d)
    scene.tool_settings.use_keyframe_insert_auto = True

    calls = []
    fake_window = SimpleNamespace(
        cursor_modal_set=lambda shape: calls.append(("hide", shape)),
        cursor_modal_restore=lambda: calls.append(("restore",)),
        cursor_warp=lambda x, y: calls.append(("warp", x, y)),
    )

    def operator():
        op = SimpleNamespace(
            _rv3d=rv3d, _camera=camera, _pilot_requested=True,
            _pilot_camera=None, _pilot_dirty=False,
            _flight_started=False, _cursor_hidden=False, _closed=False,
            _original_lock_rotation=rv3d.lock_rotation,
            _window=fake_window, _held=set(), _moved=False,
            _last_tick=time.monotonic() - 0.05, _speed_scale=1.0,
            _timer=bpy.context.window_manager.event_timer_add(1 / 120, window=window),
            _start_mouse=(100, 100), _last_mouse=(100, 100),
            _center=(200, 200), _bounds=(0, 0, 400, 400), _ignore_warp=False,
            report=lambda levels, message: calls.append(("warning", message)),
        )
        op._start_flight = lambda ctx: fly.VIEW3D_OT_ue_viewport_fly._start_flight(op, ctx)
        op._apply_pilot_pose = lambda ctx: fly.VIEW3D_OT_ue_viewport_fly._apply_pilot_pose(op, ctx)
        op._finish = lambda ctx, show_menu=False, revert_pilot=False: (
            fly.VIEW3D_OT_ue_viewport_fly._finish(op, ctx, show_menu, revert_pilot))
        return op

    # A tap starts a session but writes no camera transform.
    tap = operator()
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(tap, bpy.context, event("W")) == {"RUNNING_MODAL"}
    assert rv3d.view_perspective == "CAMERA"
    assert camera.matrix_basis == original_basis
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(tap, bpy.context, event("W", "RELEASE")) == {"RUNNING_MODAL"}
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(tap, bpy.context, event("RIGHTMOUSE", "RELEASE")) == {"FINISHED"}
    assert camera.matrix_basis == original_basis

    # Parent stays untouched; sequential movement uses the cached world pose.
    committed = operator()
    parent_start = parent.matrix_basis.copy()
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(committed, bpy.context, event("W")) == {"RUNNING_MODAL"}
    committed._last_tick -= 0.05
    fly.VIEW3D_OT_ue_viewport_fly.modal(committed, bpy.context, event("TIMER"))
    committed._last_tick -= 0.05
    fly.VIEW3D_OT_ue_viewport_fly.modal(committed, bpy.context, event("TIMER"))
    moved = committed._pilot_location.copy()
    assert (moved - original_world.translation).length > 0.4
    fly.VIEW3D_OT_ue_viewport_fly.modal(committed, bpy.context, event("W", "RELEASE"))
    fly.VIEW3D_OT_ue_viewport_fly.modal(committed, bpy.context, event("MOUSEMOVE", x=120, y=110))
    rotated = committed._pilot_rotation.copy()
    assert (rotated - original_world.to_quaternion()).magnitude > 0
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(committed, bpy.context, event("RIGHTMOUSE", "RELEASE")) == {"FINISHED"}
    bpy.context.view_layer.update()
    assert (camera.matrix_world.translation - moved).length < 1e-4
    assert parent.matrix_basis == parent_start
    assert rv3d.view_perspective == "CAMERA"
    assert camera.data.type == original_projection and camera.data.lens == original_lens
    assert not (camera.animation_data and camera.animation_data.action)

    # Escape restores the exact starting basis after both motion types.
    before_cancel = camera.matrix_basis.copy()
    cancelled = operator()
    fly.VIEW3D_OT_ue_viewport_fly.modal(cancelled, bpy.context, event("MOUSEMOVE", x=130, y=120))
    assert cancelled._pilot_dirty
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(cancelled, bpy.context, event("ESC")) == {"FINISHED"}
    assert camera.matrix_basis == before_cancel
    fly.VIEW3D_OT_ue_viewport_fly.cancel(cancelled, bpy.context)
    assert camera.matrix_basis == before_cancel

    # Active constraint, transform lock, and camera-parent lock refuse on input.
    camera.lock_location[0] = True
    assert "locked" in fly.pilot_block_reason(camera)
    blocked = operator()
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(blocked, bpy.context, event("W")) == {"CANCELLED"}
    assert not blocked._flight_started and not blocked._cursor_hidden
    assert camera.matrix_basis == before_cancel
    camera.lock_location[0] = False
    camera.use_camera_lock_parent = True
    assert "Parent Lock" in fly.pilot_block_reason(camera)
    camera.use_camera_lock_parent = False
    constraint = camera.constraints.new("COPY_LOCATION")
    constraint.target = bpy.data.objects["Cube"]
    assert "constraint" in fly.pilot_block_reason(camera)
    constraint.mute = True
    assert fly.pilot_block_reason(camera) is None
    assert "not editable" in fly.pilot_block_reason(SimpleNamespace(is_editable=False))

    # Orthographic camera projection remains orthographic while its pose moves.
    camera.data.type = "ORTHO"
    ortho_scale = camera.data.ortho_scale
    space.lock_camera = True
    rv3d.view_perspective = "CAMERA"
    assert fly.should_pilot_camera(rv3d)
    ortho = operator()
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(ortho, bpy.context, event("W")) == {"RUNNING_MODAL"}
    ortho._last_tick -= 0.05
    fly.VIEW3D_OT_ue_viewport_fly.modal(ortho, bpy.context, event("TIMER"))
    assert ortho._pilot_dirty and rv3d.view_perspective == "CAMERA"
    assert camera.data.type == "ORTHO" and camera.data.ortho_scale == ortho_scale
    assert fly.VIEW3D_OT_ue_viewport_fly.modal(ortho, bpy.context, event("ESC")) == {"FINISHED"}
    camera.data.type = original_projection

    # A regular viewport stays free, regardless of camera selection or lock.
    space.lock_camera = False
    rv3d.view_perspective = "PERSP"
    bpy.context.view_layer.objects.active = camera
    camera.select_set(True)
    assert not fly.should_pilot_camera(rv3d)
    preview_basis = camera.matrix_basis.copy()
    preview = operator()
    preview._pilot_requested = fly.should_pilot_camera(rv3d)
    assert preview._start_flight(bpy.context)
    assert preview._pilot_camera is None and rv3d.view_perspective == "PERSP"
    assert camera.matrix_basis == preview_basis
    preview._finish(bpy.context)

fly.unregister()
print("UE_NAVIGATION_CAMERA_TEST_OK")
