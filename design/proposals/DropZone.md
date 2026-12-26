# DropZone (proposed component)

For New edit (`NewEdit.md`): drop reference videos or footage, or choose them. No current component does
this.

- **Look:** a dashed 1px `--line-strong` border, `--radius-md`, and `--space-4` / `--space-3` padding.
  Inside, centred: an icon (20), one body line ("Drop your video here"), a caption hint, then an optional
  action (a `Button` such as "Choose file", or a `TextField` for links).
- **States:**
  - **Rest.**
  - **Drag over:** the border becomes `--signal` and the background `--bg-2`, with "Drop to add". The
    text changes too, so the state isn't shown by colour alone.
  - **Disabled.**
  - **Rejected:** a file of the wrong type gets a `--danger` caption, "Only video files: mp4, mov, mkv…".
- **Keyboard:** the zone isn't a focus stop. Its action button is, so keyboard users choose the file
  there. Screen readers get the hint as the button's description.
- **Motion:** only the border colour transitions (`--dur-fast`), and it stops under Reduce Motion.
- **Props:** `{ icon, title, hint?, accept: string[], multiple?, onFiles(paths), action?, disabled? }`.
  In Resolve's plugin, Electron gives dropped files a path. In the Tauri app the window's drag-drop event
  gives paths. In a browser preview there are only names, so it falls back to the picker.
