"""Research Queue: create / update its Steam Workshop item through your logged-in Steam client.
Uses the game's own steam_api64.dll (Steamworks UGC). No password is entered anywhere.
Adapted from hideonkusa's MIT-licensed uploader (github.com/hideonkusa/whiskerwood-home-near-work).

Put this file in a folder together with:
    workshop_description.txt   (the Workshop description, Steam BBCode)
    preview.jpg                (square image, under 1 MB)

Steam must be running and signed in. Whiskerwood should be closed.

    python workshop_upload.py create                 -> new PRIVATE item, uploads files + preview + description
    python workshop_upload.py update <id> ["note"]   -> re-uploads files + preview + description (keeps visibility)
    python workshop_upload.py text <id>              -> description/title only
    python workshop_upload.py visibility <id> public|private|unlisted|friends

The uploaded files are ResearchQueue.pak and ResearchQueue.uplugin, copied from your installed mod folder
(%LOCALAPPDATA%\\Whiskerwood\\Saved\\mods\\ResearchQueue), so run Cook & Install first.
"""
import ctypes as C
import json, os, shutil, sys, time

APPID = 2489330
TITLE = "Research Queue"
MOD = "ResearchQueue"
GAME_DIR = os.environ.get("WHISKERWOOD_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\Whiskerwood")
DLL = os.path.join(GAME_DIR, r"Engine\Binaries\ThirdParty\Steamworks\Steamv164\Win64\steam_api64.dll")
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.environ["LOCALAPPDATA"], "Whiskerwood", "Saved", "mods", MOD)
CONTENT = os.path.join(HERE, "content")          # staging copy, so your installed mod is never touched
PREVIEW = os.path.join(HERE, "preview.jpg")
DESC = os.path.join(HERE, "workshop_description.txt")
STATE = os.path.join(HERE, "workshop_item.json")
VIS = {"public": 0, "friends": 1, "private": 2, "unlisted": 3}

if not os.path.isfile(DLL):
    raise SystemExit(f"steam_api64.dll not found at {DLL}\nSet WHISKERWOOD_DIR to your game folder.")
os.environ["SteamAppId"] = str(APPID)
os.environ["SteamGameId"] = str(APPID)
api = C.CDLL(DLL)
u64, u32, i32, b8, cp, vp = C.c_uint64, C.c_uint32, C.c_int32, C.c_bool, C.c_char_p, C.c_void_p


def fn(name, res, *args):
    f = getattr(api, name)
    f.restype, f.argtypes = res, list(args)
    return f


InitFlat = fn("SteamAPI_InitFlat", i32, C.c_char_p)
RunCallbacks = fn("SteamAPI_RunCallbacks", None)
Shutdown = fn("SteamAPI_Shutdown", None)
UGC = fn("SteamAPI_SteamUGC_v021", vp)
UTILS = fn("SteamAPI_SteamUtils_v010", vp)
CreateItem = fn("SteamAPI_ISteamUGC_CreateItem", u64, vp, u32, i32)
StartUpdate = fn("SteamAPI_ISteamUGC_StartItemUpdate", u64, vp, u32, u64)
SetTitle = fn("SteamAPI_ISteamUGC_SetItemTitle", b8, vp, u64, cp)
SetDesc = fn("SteamAPI_ISteamUGC_SetItemDescription", b8, vp, u64, cp)
SetLang = fn("SteamAPI_ISteamUGC_SetItemUpdateLanguage", b8, vp, u64, cp)
SetVis = fn("SteamAPI_ISteamUGC_SetItemVisibility", b8, vp, u64, i32)
SetContent = fn("SteamAPI_ISteamUGC_SetItemContent", b8, vp, u64, cp)
SetPreview = fn("SteamAPI_ISteamUGC_SetItemPreview", b8, vp, u64, cp)
Submit = fn("SteamAPI_ISteamUGC_SubmitItemUpdate", u64, vp, u64, cp)
Progress = fn("SteamAPI_ISteamUGC_GetItemUpdateProgress", i32, vp, u64, C.POINTER(u64), C.POINTER(u64))
IsDone = fn("SteamAPI_ISteamUtils_IsAPICallCompleted", b8, vp, u64, C.POINTER(b8))
GetResult = fn("SteamAPI_ISteamUtils_GetAPICallResult", b8, vp, u64, vp, i32, i32, C.POINTER(b8))


class CreateItemResult(C.Structure):  # callback 3403
    _pack_ = 8
    _fields_ = [("eResult", i32), ("fileId", u64), ("needsLegal", b8)]


class SubmitItemUpdateResult(C.Structure):  # callback 3404
    _pack_ = 8
    _fields_ = [("eResult", i32), ("needsLegal", b8), ("fileId", u64)]


def wait(utils, call, struct, cb_id, handle=None, ugc=None, timeout=900):
    failed = b8(False)
    t0, last = time.time(), None
    while not IsDone(utils, call, C.byref(failed)):
        RunCallbacks()
        if handle is not None:
            done, total = u64(0), u64(0)
            st = Progress(ugc, handle, C.byref(done), C.byref(total))
            if (st, done.value) != last:
                print(f"  uploading: status={st} {done.value}/{total.value} bytes", flush=True)
                last = (st, done.value)
        if time.time() - t0 > timeout:
            raise TimeoutError("Steam call timed out")
        time.sleep(0.2)
    res = struct()
    ok = GetResult(utils, call, C.byref(res), C.sizeof(res), cb_id, C.byref(failed))
    if not ok or failed.value:
        raise RuntimeError(f"GetAPICallResult failed (ok={ok}, failed={failed.value})")
    return res


def stage_content():
    for f in (f"{MOD}.pak", f"{MOD}.uplugin"):
        if not os.path.isfile(os.path.join(SRC, f)):
            raise SystemExit(f"Missing {os.path.join(SRC, f)} - run Cook & Install first.")
    if os.path.isdir(CONTENT):
        shutil.rmtree(CONTENT)
    os.makedirs(CONTENT)
    for f in (f"{MOD}.pak", f"{MOD}.uplugin"):
        shutil.copy2(os.path.join(SRC, f), CONTENT)
    print("  content:", ", ".join(os.listdir(CONTENT)))


def push(ugc, utils, fid, with_files, vis=None, note=""):
    if with_files:
        if not os.path.isfile(PREVIEW):
            raise SystemExit(f"Missing {PREVIEW}")
        if os.path.getsize(PREVIEW) > 1024 * 1024:
            raise SystemExit("preview.jpg must be under 1 MB")
        stage_content()
    h = StartUpdate(ugc, APPID, fid)
    assert SetLang(ugc, h, b"english")
    assert SetTitle(ugc, h, TITLE.encode("utf-8"))
    assert SetDesc(ugc, h, open(DESC, encoding="utf-8").read().encode("utf-8"))
    if with_files:
        assert SetContent(ugc, h, CONTENT.encode("mbcs"))
        assert SetPreview(ugc, h, PREVIEW.encode("mbcs"))
    if vis is not None:
        assert SetVis(ugc, h, vis)
    r = wait(utils, Submit(ugc, h, note.encode("utf-8")), SubmitItemUpdateResult, 3404, h, ugc)
    print(f"  submit result={r.eResult} (1 = OK) needsLegal={r.needsLegal}", flush=True)
    if r.eResult != 1:
        raise SystemExit(f"Upload failed, Steam EResult={r.eResult}")
    if r.needsLegal:
        print("  NOTE: accept the Steam Workshop legal agreement on the item page, or it stays hidden.")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    err = C.create_string_buffer(1024)
    rc = InitFlat(err)
    if rc != 0:
        raise SystemExit(f"Steam init failed ({rc}): {err.value.decode(errors='replace')}\nIs Steam running and signed in?")
    ugc, utils = UGC(), UTILS()
    try:
        cmd = sys.argv[1]
        if cmd == "create":
            r = wait(utils, CreateItem(ugc, APPID, 0), CreateItemResult, 3403)
            print(f"created result={r.eResult} id={r.fileId}", flush=True)
            if r.eResult != 1:
                raise SystemExit("CreateItem failed")
            fid = r.fileId
            json.dump({"fileId": fid}, open(STATE, "w"))
            push(ugc, utils, fid, True, VIS["private"], "v1.0 initial release")
        elif cmd == "update":
            fid = int(sys.argv[2])
            push(ugc, utils, fid, True, None, sys.argv[3] if len(sys.argv) > 3 else "Update")
        elif cmd == "text":
            fid = int(sys.argv[2])
            push(ugc, utils, fid, False)
        elif cmd == "visibility":
            fid, v = int(sys.argv[2]), sys.argv[3]
            h = StartUpdate(ugc, APPID, fid)
            assert SetVis(ugc, h, VIS[v])
            r = wait(utils, Submit(ugc, h, b""), SubmitItemUpdateResult, 3404, h, ugc)
            print(f"visibility -> {v} (result={r.eResult})")
        else:
            raise SystemExit(__doc__)
        print(f"https://steamcommunity.com/sharedfiles/filedetails/?id={fid}")
    finally:
        Shutdown()


if __name__ == "__main__":
    main()
