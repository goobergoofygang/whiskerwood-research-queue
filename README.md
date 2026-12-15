# Research Queue

A pure Blueprint mod for [Whiskerwood](https://store.steampowered.com/app/2489330/Whiskerwood/) that lets you line up research. When the current research finishes, the next tech in your queue starts on its own, so the Research Lab never sits idle.

- **Steam Workshop:** https://steamcommunity.com/sharedfiles/filedetails/?id=3856773647
- No UE4SS or other loader. Works on existing saves.

![Research Queue panel](workshop/preview.jpg)

## Install

Subscribe on the Steam Workshop, **or** download `ResearchQueue.zip` from [Releases](../../releases) and unzip it into
`%LOCALAPPDATA%\Whiskerwood\Saved\mods\ResearchQueue\`. Don't use both at once.

## Using it

- Open the Research Lab screen: the **Research queue** panel appears on the left.
- Press **+** to list the techs you can research right now (prerequisites and tier already met), then click one to queue it.
- Reorder by **dragging** a row, or with the **up/down** arrows. **Trash** removes an entry.
- Entry **#1 is always the active research**. Moving something to the top switches the lab to it; the game keeps progress on the one you left.
- The queue is saved with your save game.

## Logs and bug reports

Activity is written to `%LOCALAPPDATA%\Whiskerwood\Saved\Logs\modlog.txt`, tagged `[ResearchQueue]`
(for example `ready, queue=...`, `finished ...`, `switching to queue #1: ...`).
Please include those lines, plus what you expected, in bug reports.

## Building from source

1. Set up the Whiskerwood modkit: https://github.com/Whiskerwood-Modding/Whiskerwood-Project (custom UE 5.8).
   Run its `Automation\update.bat` after every game patch.
2. Mod Tools → **New mod...** → `ResearchQueue`, and add an Actor Blueprint `BP_MapLoad` in `Content/Mods/ResearchQueue/`.
3. Build the three widgets as described in [docs/widgets.md](docs/widgets.md), including the drag-and-drop overrides on `WBP_QueueRow`.
4. Run `tools/add_researchqueue_vars.py` in the editor (Tools > Execute Python Script) to add BP_MapLoad's variables.
5. Open BP_MapLoad's Event Graph, select all, delete, paste `blueprints/BP_MapLoad.txt`, then right-click → Refresh All Nodes.
6. Compile, Save All, then Mod Tools > Cook & Install (copy `ResearchQueue.uplugin` into the installed mod folder if it's missing).
7. Load a save: the log should show `[ResearchQueue] ready` and `panel added to viewport`.

If a node shows *"'Target' must have a connection"* after pasting (it happened once on a Log Message), drag from its Target pin and add **Get Mod API**.

`tools/generator/` is the Python that writes `blueprints/BP_MapLoad.txt` (`python ResearchQueue_graph.py out.txt`).
`workshop/` holds the Workshop description, both previews and `workshop_upload.py` (Steamworks UGC through your logged-in Steam client).

## License

MIT, see [LICENSE](LICENSE). Created using the Whiskerwood modkit https://github.com/Whiskerwood-Modding/Whiskerwood-Project.
Whiskerwood is a trademark of its respective owners; this project is not affiliated with them.
