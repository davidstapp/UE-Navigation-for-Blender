"""UE Navigation: right-mouse, game-style navigation for Blender's 3D View."""

import time

import bpy
from mathutils import Matrix, Quaternion, Vector


_KEYS = {"W", "A", "S", "D", "Q", "E"}
_KEYMAPS = []
_DRAG_PIXELS = 4
_EDGE_MARGIN = 24
_TRANSFORM_CHANNELS = (
    "location", "rotation_euler", "rotation_quaternion", "rotation_axis_angle",
    "scale", "delta_location", "delta_rotation_euler",
    "delta_rotation_quaternion", "delta_scale",
)


def settings(context):
    addon = context.preferences.addons.get(__package__ or __name__)
    return addon.preferences if addon else None


def movement_vector(rotation, held):
    """Return a normalized world-space movement direction."""
    direction = Vector((0.0, 0.0, 0.0))
    forward = rotation @ Vector((0.0, 0.0, -1.0))
    right = rotation @ Vector((1.0, 0.0, 0.0))
    if "W" in held:
        direction += forward
    if "S" in held:
        direction -= forward
    if "D" in held:
        direction += right
    if "A" in held:
        direction -= right
    if "E" in held:
        direction.z += 1.0
    if "Q" in held:
        direction.z -= 1.0
    if direction.length_squared:
        direction.normalize()
    return direction


def rotate_view(rotation, dx, dy, sensitivity):
    """Yaw around world up and pitch around the view's local right axis."""
    yaw = Quaternion((0.0, 0.0, 1.0), -dx * sensitivity)
    candidate = yaw @ rotation @ Quaternion((1.0, 0.0, 0.0), dy * sensitivity)
    # Keep a small margin from vertical to avoid a disorienting flip.
    if abs((candidate @ Vector((0.0, 0.0, -1.0))).z) > 0.995:
        candidate = yaw @ rotation
    return candidate.normalized()


def look_in_place(rv3d, dx, dy, sensitivity):
    """Rotate the view while preserving the perspective eye position."""
    offset = Vector((0.0, 0.0, rv3d.view_distance))
    eye = rv3d.view_location + rv3d.view_rotation @ offset
    rotation = rotate_view(rv3d.view_rotation, dx, dy, sensitivity)
    rv3d.view_rotation = rotation
    rv3d.view_location = eye - rotation @ offset


def enter_free_perspective(rv3d, camera=None):
    """Make the targeted subview flyable without changing any scene object."""
    old_lock = rv3d.lock_rotation
    rv3d.lock_rotation = False
    if rv3d.view_perspective == "CAMERA" and camera is not None:
        rotation = camera.matrix_world.to_quaternion()
        eye = camera.matrix_world.translation
        rv3d.view_perspective = "PERSP"
        rv3d.view_rotation = rotation
        rv3d.view_location = eye - rotation @ Vector((0.0, 0.0, rv3d.view_distance))
    else:
        rv3d.view_perspective = "PERSP"
    return old_lock


def pilot_block_reason(camera):
    """Return why a looked-through camera cannot be safely piloted."""
    if camera is None:
        return "Camera View has no camera to pilot"
    if not camera.is_editable:
        return "The looked-through camera is linked or not editable"
    if camera.parent is not None and getattr(camera, "use_camera_lock_parent", False):
        return "Camera Parent Lock is unsupported; turn it off to pilot this camera"
    if any(camera.lock_location) or any(camera.lock_rotation):
        return "The looked-through camera has locked transform axes"
    if any(not constraint.mute and constraint.influence > 0.0 for constraint in camera.constraints):
        return "The looked-through camera has an active transform constraint"
    return None


def target_camera(space, scene):
    """Choose the camera this viewport actually looks through."""
    return space.camera if space.use_local_camera and space.camera else scene.camera


def should_pilot_camera(rv3d):
    """Camera View itself opts into piloting when Fly is enabled."""
    return rv3d.view_perspective == "CAMERA"


def capture_transform_channels(camera):
    return {name: tuple(getattr(camera, name)) for name in _TRANSFORM_CHANNELS} | {
        "rotation_mode": camera.rotation_mode,
    }


def restore_transform_channels(camera, channels):
    camera.rotation_mode = channels["rotation_mode"]
    for name in _TRANSFORM_CHANNELS:
        setattr(camera, name, channels[name])


def context_menu_name(context):
    """The standard right-click menu for common viewport modes."""
    mode = context.mode
    menus = {
        "OBJECT": "VIEW3D_MT_object_context_menu",
        "POSE": "VIEW3D_MT_pose_context_menu",
        "EDIT_MESH": "VIEW3D_MT_edit_mesh_context_menu",
        "EDIT_CURVE": "VIEW3D_MT_edit_curve_context_menu",
        "EDIT_CURVES": "VIEW3D_MT_edit_curves_context_menu",
        "EDIT_ARMATURE": "VIEW3D_MT_armature_context_menu",
        "EDIT_LATTICE": "VIEW3D_MT_edit_lattice_context_menu",
        "EDIT_METABALL": "VIEW3D_MT_edit_metaball_context_menu",
        "EDIT_TEXT": "VIEW3D_MT_edit_font_context_menu",
        "PARTICLE": "VIEW3D_MT_particle_context_menu",
        "SCULPT": "VIEW3D_PT_sculpt_context_menu",
        "PAINT_TEXTURE": "VIEW3D_PT_paint_texture_context_menu",
        "PAINT_VERTEX": "VIEW3D_PT_paint_vertex_context_menu",
        "PAINT_WEIGHT": "VIEW3D_PT_paint_weight_context_menu",
        "PAINT_GREASE_PENCIL": "VIEW3D_PT_greasepencil_draw_context_menu",
        "EDIT_GREASE_PENCIL": "VIEW3D_MT_greasepencil_edit_context_menu",
        "SCULPT_GREASE_PENCIL": "VIEW3D_PT_greasepencil_sculpt_context_menu",
        "WEIGHT_GREASE_PENCIL": "VIEW3D_PT_greasepencil_weight_context_menu",
        "VERTEX_GREASE_PENCIL": "VIEW3D_PT_greasepencil_vertex_paint_context_menu",
    }
    return menus.get(mode)


class UE_VIEWPORT_FLY_preferences(bpy.types.AddonPreferences):
    bl_idname = __package__ or __name__

    enabled: bpy.props.BoolProperty(name="Enable Fly Navigation", default=True)
    speed: bpy.props.FloatProperty(name="Fly Speed", default=5.0, min=0.05, max=10000.0, subtype="DISTANCE")
    sensitivity: bpy.props.FloatProperty(name="Mouse Sensitivity", default=0.0025, min=0.0001, max=0.05, precision=4)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "enabled")
        layout.prop(self, "speed")
        layout.prop(self, "sensitivity")


class VIEW3D_OT_ue_viewport_fly_toggle(bpy.types.Operator):
    bl_idname = "view3d.ue_viewport_fly_toggle"
    bl_label = "Toggle UE Navigation"
    bl_description = "Enable or disable right-mouse flight in all 3D Views; Fly pilots cameras in Camera View"

    def execute(self, context):
        prefs = settings(context)
        if prefs is None:
            return {"CANCELLED"}
        prefs.enabled = not prefs.enabled
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        return {"FINISHED"}


def draw_header(self, context):
    prefs = settings(context)
    enabled = prefs.enabled if prefs else True
    self.layout.operator(VIEW3D_OT_ue_viewport_fly_toggle.bl_idname,
                         text="Fly", depress=enabled)


class VIEW3D_OT_ue_viewport_fly(bpy.types.Operator):
    bl_idname = "view3d.ue_viewport_fly"
    bl_label = "UE Navigation Fly"
    bl_description = "Hold right mouse and use WASD to fly or pilot the camera in Camera View; Q/E move vertically"
    bl_options = {"INTERNAL", "BLOCKING"}

    @classmethod
    def poll(cls, context):
        prefs = settings(context)
        return (context.area is not None and context.area.type == "VIEW_3D"
                and context.region is not None and context.region.type == "WINDOW"
                and context.region_data is not None
                and (prefs is None or prefs.enabled))

    def invoke(self, context, event):
        if event.type != "RIGHTMOUSE" or event.value != "PRESS":
            return {"CANCELLED"}
        self._rv3d = context.region_data
        space = context.space_data
        self._camera = target_camera(space, context.scene)
        self._pilot_requested = should_pilot_camera(self._rv3d)
        self._pilot_camera = None
        self._pilot_dirty = False
        self._flight_started = False
        self._cursor_hidden = False
        self._original_lock_rotation = self._rv3d.lock_rotation
        self._window = context.window
        self._held = set()
        self._start_mouse = (event.mouse_x, event.mouse_y)
        self._last_mouse = self._start_mouse
        self._center = (context.region.x + context.region.width // 2,
                        context.region.y + context.region.height // 2)
        self._bounds = (context.region.x, context.region.y,
                        context.region.x + context.region.width,
                        context.region.y + context.region.height)
        self._ignore_warp = False
        self._moved = False
        self._last_tick = time.monotonic()
        self._closed = False
        self._speed_scale = 1.0
        self._timer = context.window_manager.event_timer_add(1.0 / 120.0, window=self._window)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _finish(self, context, show_menu=False, revert_pilot=False):
        if self._closed:
            return {"FINISHED"}
        self._closed = True
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        if self._cursor_hidden:
            self._window.cursor_modal_restore()
            self._cursor_hidden = False
        if revert_pilot and self._pilot_camera is not None and self._pilot_dirty:
            self._pilot_camera.matrix_basis = self._pilot_basis_start.copy()
            restore_transform_channels(self._pilot_camera, self._pilot_channels_start)
            self._pilot_dirty = False
            context.area.tag_redraw()
        if self._flight_started and self._pilot_camera is None:
            self._rv3d.lock_rotation = self._original_lock_rotation
        if show_menu:
            menu = context_menu_name(context)
            if menu and hasattr(bpy.types, menu):
                if "_PT_" in menu:
                    bpy.ops.wm.call_panel("INVOKE_DEFAULT", name=menu)
                else:
                    bpy.ops.wm.call_menu("INVOKE_DEFAULT", name=menu)
        return {"FINISHED"}

    def _start_flight(self, context):
        if not self._flight_started:
            if self._pilot_requested:
                reason = pilot_block_reason(self._camera)
                if reason:
                    self.report({"WARNING"}, reason)
                    return False
                self._pilot_camera = self._camera
                self._pilot_basis_start = self._camera.matrix_basis.copy()
                self._pilot_channels_start = capture_transform_channels(self._camera)
                self._pilot_location, self._pilot_rotation, self._pilot_scale = self._camera.matrix_world.decompose()
            else:
                self._original_lock_rotation = enter_free_perspective(self._rv3d, self._camera)
            self._flight_started = True
            self._window.cursor_modal_set("NONE")
            self._cursor_hidden = True
            context.area.tag_redraw()
        return True

    def _apply_pilot_pose(self, context):
        self._pilot_camera.matrix_world = Matrix.LocRotScale(
            self._pilot_location, self._pilot_rotation, self._pilot_scale)
        self._pilot_dirty = True
        context.area.tag_redraw()

    def cancel(self, context):
        self._finish(context, revert_pilot=True)

    def modal(self, context, event):
        if event.type == "RIGHTMOUSE" and event.value == "RELEASE":
            return self._finish(context, show_menu=not self._moved)
        if event.type in {"ESC", "WINDOW_DEACTIVATE"}:
            return self._finish(context, revert_pilot=True)
        if event.type in _KEYS:
            if event.value == "PRESS":
                if not self._start_flight(context):
                    self._finish(context)
                    return {"CANCELLED"}
                self._held.add(event.type)
                self._moved = True
            elif event.value == "RELEASE":
                self._held.discard(event.type)
            return {"RUNNING_MODAL"}
        if event.type == "WHEELUPMOUSE":
            self._speed_scale = min(self._speed_scale * 1.25, 1000.0)
            self._moved = True
            return {"RUNNING_MODAL"}
        if event.type == "WHEELDOWNMOUSE":
            self._speed_scale = max(self._speed_scale / 1.25, 0.001)
            self._moved = True
            return {"RUNNING_MODAL"}
        if event.type == "MOUSEMOVE":
            if self._ignore_warp and (event.mouse_x, event.mouse_y) == self._center:
                self._ignore_warp = False
                return {"RUNNING_MODAL"}
            self._ignore_warp = False
            if (event.mouse_x, event.mouse_y) == self._last_mouse:
                return {"RUNNING_MODAL"}
            if not self._moved and abs(event.mouse_x - self._start_mouse[0]) + abs(event.mouse_y - self._start_mouse[1]) < _DRAG_PIXELS:
                return {"RUNNING_MODAL"}
            if not self._start_flight(context):
                self._finish(context)
                return {"CANCELLED"}
            self._moved = True
            dx = event.mouse_x - self._last_mouse[0]
            dy = event.mouse_y - self._last_mouse[1]
            if dx or dy:
                prefs = settings(context)
                if self._pilot_camera is not None:
                    self._pilot_rotation = rotate_view(
                        self._pilot_rotation, dx, dy, prefs.sensitivity if prefs else 0.0025)
                    self._apply_pilot_pose(context)
                else:
                    look_in_place(self._rv3d, dx, dy, prefs.sensitivity if prefs else 0.0025)
                self._last_mouse = (event.mouse_x, event.mouse_y)
                left, bottom, right, top = self._bounds
                if (event.mouse_x <= left + _EDGE_MARGIN or event.mouse_x >= right - _EDGE_MARGIN
                        or event.mouse_y <= bottom + _EDGE_MARGIN or event.mouse_y >= top - _EDGE_MARGIN):
                    self._last_mouse = self._center
                    self._ignore_warp = True
                    self._window.cursor_warp(*self._center)
                context.area.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type == "TIMER" and self._timer is not None:
            now = time.monotonic()
            elapsed = now - self._last_tick
            # Event has no timer identity in Blender 5.2. Other timers may also
            # arrive; elapsed-time movement prevents extra distance from them.
            if elapsed < 1.0 / 240.0:
                return {"PASS_THROUGH"}
            dt = min(elapsed, 0.1)
            self._last_tick = now
            if self._held:
                prefs = settings(context)
                if self._pilot_camera is not None:
                    direction = movement_vector(self._pilot_rotation, self._held)
                    if direction.length_squared:
                        self._pilot_location += direction * (prefs.speed if prefs else 5.0) * self._speed_scale * dt
                        self._apply_pilot_pose(context)
                else:
                    direction = movement_vector(self._rv3d.view_rotation, self._held)
                    self._rv3d.view_location += direction * (prefs.speed if prefs else 5.0) * self._speed_scale * dt
                context.area.tag_redraw()
            return {"PASS_THROUGH"}
        # Other modal events remain available to Blender where possible.
        return {"PASS_THROUGH"}


_CLASSES = (UE_VIEWPORT_FLY_preferences, VIEW3D_OT_ue_viewport_fly_toggle,
            VIEW3D_OT_ue_viewport_fly)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.VIEW3D_HT_header.append(draw_header)
    keyconfig = bpy.context.window_manager.keyconfigs.addon
    if keyconfig:
        # Mode keymaps are searched before the generic 3D View keymap.
        mode_keymaps = (
            "Object Mode", "Pose", "Mesh", "Armature", "Metaball", "Lattice",
            "Font", "Curve", "Curves", "Particle", "Point Cloud", "Sculpt",
            "Sculpt Curves", "Image Paint", "Vertex Paint", "Weight Paint",
            "Grease Pencil Draw Mode", "Grease Pencil Edit Mode",
            "Grease Pencil Sculpt Mode", "Grease Pencil Weight Paint",
            "Grease Pencil Vertex Paint",
        )
        for keymap_name in (*mode_keymaps, "3D View"):
            space_type = "VIEW_3D" if keymap_name == "3D View" else "EMPTY"
            keymap = keyconfig.keymaps.new(name=keymap_name, space_type=space_type)
            item = keymap.keymap_items.new(VIEW3D_OT_ue_viewport_fly.bl_idname,
                                            "RIGHTMOUSE", "PRESS", head=True)
            _KEYMAPS.append((keymap, item))


def unregister():
    bpy.types.VIEW3D_HT_header.remove(draw_header)
    for keymap, item in _KEYMAPS:
        keymap.keymap_items.remove(item)
    _KEYMAPS.clear()
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
