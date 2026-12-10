# UE Navigation for Blender

![UE Navigation demo showing the Fly toolbar button and first-person viewport movement in Blender](docs/media/ue-navigation-demo.gif)

Hold right mouse to look around a Blender viewport and use WASD to move, like in the Unreal Editor. In a regular 3D View, flight moves the viewport independently of scene cameras. It also features a **FLY** button in top right of the viewport for enabling or disabling the feature.

## Install

1. Download **UE-Navigation-1.3.1.zip** from the [latest release](https://github.com/davidstapp/UE-Navigation-for-Blender/releases/latest). Leave the ZIP intact.
2. In Blender, open **Edit → Preferences → Get Extensions**.
3. In the top-right menu, choose **Install from Disk** and select the ZIP. Make sure **UE Navigation** is enabled.

The extension targets Blender 4.2 and later. This release was tested on Blender 5.2.1 LTS.

## Controls

| Input | Action |
| --- | --- |
| Hold right mouse + move mouse | Look around. The cursor hides during flight. |
| Hold right mouse + W / S | Move forward or backward along the view. |
| Hold right mouse + A / D | Strafe left or right. |
| Hold right mouse + Q / E | Move down or up in world space. |
| Hold right mouse + scroll | Adjust movement speed for the current hold. |
| Release right mouse | Keep the view and exit flight. |

Use the **Fly** button in the top right of any 3D View header to turn navigation on or off across all viewports. Turn it off when you need Blender's native right-drag tools, including brush stencil positioning and Texture Paint clone dragging. A stationary right-click opens the usual context menu in common modes with Fly enabled.

The same **Fly** toggle also enables camera piloting. Press **Numpad 0** to enter Camera View, then hold right mouse and use mouse look and **WASD** to move the camera. Release right mouse to keep the shot, or press **Esc** during flight to restore the starting pose.

Starting flight in an orthographic viewport switches it to free Perspective. In Quad View, flight targets the pane under the pointer. Adjust base movement speed and mouse sensitivity in the add-on preferences.

## Build and test

Run these commands from the repository root with Blender on your PATH.

```sh
blender --background --factory-startup --python-exit-code 1 --python test_blender.py
blender --background --factory-startup --python-exit-code 1 --python test_camera_pilot.py
blender --command extension build --source-dir .
```

## Maintainer and license

Maintained by **David Stapp**. Released under [GPL-3.0-or-later](LICENSE).
