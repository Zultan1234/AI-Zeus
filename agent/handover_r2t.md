# Handover: R2T "AI camera" for AI Zeus (status 8 Nov 2026: STOPPED, not working)

Read this before touching the R2T code again. It explains:
- what we wanted;
- how it is built;
- what was tested on the real PC and what happened;
- the explanations we know are wrong and the open questions;
- what a fix needs.

---

## 1. Goal

AI Zeus (a Python agent plus an Arma 3 mission) sometimes needs to SEE a place: is a composition clipping, is the truck under the shed, what does the compound look like.

V014 used screenshots of the host's screen (mss / Pillow) sent to DeepSeek Flash. That fails whenever the host looks elsewhere: 10 of 10 looks were wasted in the V014 playtest.

The plan was an **independent camera**:
- A scripted camera renders into a render-to-texture (R2T) target.
- A DLL reads that texture with the 2.22 extension API and saves a BMP.
- The agent sends the BMP to the vision model.

The host's own view never changes.

## 2. What exists (all in V015)

| Piece | Where | What it does |
| --- | --- | --- |
| R2T extension DLL | `Agent_V015\extension\aizeus_r2t_x64.dll` (v1.3), source `Agent_V015\mod_src\aizeus_r2t.c` | A separate DLL; the command bridge `aizeus_x64.dll` is untouched. Built with zig: `python -m ziglang cc -target x86_64-windows-gnu -shared -O2 -s -o aizeus_r2t_x64.dll aizeus_r2t.c`. Imports only kernel32 and the UCRT, no d3d11.dll. |
| Installer | `zeus10\delivery.py` | Copies the DLL next to `arma3_x64.exe` when the agent starts (Arma must be closed, because Windows locks loaded DLLs). Skipped only if config `vision.r2t` = `"never"`. |
| Mission rig | `aizeus15.sqf`: `AIZ15_fnc_r2tShot`, `AIZ15_fnc_r2tProbe`, `AIZ15_fnc_r2tStop` | Creates `"camera" camCreate`, then `cameraEffect ["internal","back","aizeus_r2t"]` and `"aizeus_r2t" setPiPEffect [0]`. Adds an `RscPicture` with `#(argb,512,512,1)r2t(aizeus_r2t,1.0)` on display 46 (and on 312 when Zeus is open), then calls the DLL. |
| Agent side | `zeus15\vision15.py` (`Vision15`) | Checks the DLL (`version` must contain `lock:1 r2t:1`), asks for a shot, reads the BMP, and sends it to the vision model. Falls back to the host screen. One failure turns R2T off for the session. |
| Console | `/r2t [place]`, `/r2tprobe [place]` | One test shot, or the A–D diagnostic (see 4.5). Both wait 8 s so the user can switch back into Arma (it slows down in the background). |
| Config | `config.json` → `vision.r2t` | Currently `"off"` (not used in play). `"auto"` tries it; `"never"` doesn't even install the DLL. |

## 3. The API as documented (BI wiki "Extensions", pasted by the user; the page sits behind a Cloudflare check)

- The game EXPORTS "Game Functions". The official header `RVExtensionUtil.hpp` (in github.com/arma3/RVExtensionImGui) finds them like this:

  ```cpp
  inline const void* FindRVFunction(const char* name)
  { return reinterpret_cast<void*>(GetProcAddress(GetModuleHandle(nullptr), name)); }
  ```

- `RVExtensionGLock`:
  - `RVExtensionGraphicsLockGuard* (*)()`.
  - The guard is a C++ object: vtable[0] = `ReleaseLock() const`, then a virtual destructor.
  - The wiki says the lock is required for any DirectX call, and that forgetting `ReleaseLock` freezes the game.
- `RVExtensionGData`: a **data** export, `const RVExtensionRenderInfo* const*` → `{ID3D11Device*, ID3D11DeviceContext*}`.
- `RVExtensionGGetR2TTexture` (2.22):

  ```c
  void (*)(const char* name,
           void (*onResult)(ID3D11Texture2D*, ID3D11ShaderResourceView*, ID3D11RenderTargetView*,
                            uint32_t width, uint32_t height, uint32_t lastSeenFrameID, const char* name));
  ```

  The wiki's only text: "Retrieves R2T texture's by name, name can be nullptr, in which case all textures are returned via the callback." Nothing on threads, timing, locking, or what `lastSeenFrameID` means.
- No official example reads an R2T texture. RVExtensionImGui uses GData and GLock (`GPULockScope` around rendering) but not GetR2TTexture.

## 4. What was tested on the user's PC (Arma 2.22, RHS + CBA, PiP enabled, game in focus, 65–123 fps)

### 4.1 Things that WORK
- The DLL loads (`CallExtension loaded: aizeus_r2t ... [AIZeusR2T 1.x]`).
- Both game functions are found: `version` returns `lock:1 r2t:1`.
- Taking and releasing `RVExtensionGLock` from inside `callExtension` causes no freeze or crash (thousands of times).
- The **camera itself renders**: the user saw HQ from above in the corner thumbnail. The scripted camera, the PiP and the procedural texture are all correct.

### 4.2 What does NOT work
`RVExtensionGGetR2TTexture` almost never calls `onResult`.

| Run | DLL | Requests | Callbacks | Notes |
| --- | --- | --- | --- | --- |
| 14:16 | 1.0 | a few | 0 | `frame` stayed -1 |
| 14:29 | 1.0 | ~40 | 0 | PiP on, focus on, the 3 px control existed |
| 14:36 | 1.1 | 70 | 0 | sync 0, async 0; user SAW the HQ thumbnail |
| 14:41–14:43 | 1.1 | 117 / 164 | **1 each session** | `aizeus_r2t 512x512 f4294967295`, on the first request only, then silence |
| 17:24 | 1.2 | 907 (per frame, alternating lock / no-lock, named / null) | 0 during the probe (1 earlier that session) | lock 0/454, nolock 0/453 |
| 17:52 | 1.3 | 20+ | **0** | no texture at all |

- When a callback did come, it came **synchronously**, on the calling thread, inside our call.
- `lastSeenFrameID` was **4294967295** (UINT32_MAX) in the first reports. It was 27301 once (17:24 session, a callback 2 minutes before the probe).

### 4.3 The only picture ever copied is BLACK
`shots\r2t_1.bmp` (512x512, 17:29) came from the texture pointer of one callback:
- copy to a STAGING texture, then Map, then convert to BGR;
- **every byte is 0**.

So the handed-over texture was not being drawn into, or it is not the texture the PiP picture shows.

### 4.4 Excluded explanations
- **PiP off:** no, `isPipEnabled` was true.
- **Arma unfocused:** no for the later runs (`isGameFocused` true). The first `/r2t` runs DID time out because the console had focus; fixed with the 8 s delay.
- **Wrong way of finding the functions:** no, it is the same as `FindRVFunction`.
- **Our lock blocks the engine's lookup:** no, no-lock requests got nothing either.
- **Callbacks arriving later on another thread:** none ever counted (`async:0`). The DLL counts every callback before filtering.
- **Frame-ID filtering in our code:** none exists. Every callback is logged on entry.
- **The 3 px control too small to render:** also tried with a visible 9 % and a 25 % thumbnail; still no callbacks.

### 4.5 The last test (`/r2tprobe`, DLL 1.3)
The plan, once a texture is handed over:
- retain it (AddRef);
- grab picture A (big visible thumbnail, view 1), B (view 2), C (3 px thumbnail), D (no thumbnail);
- compare checksums to see whether the retained texture keeps updating.

Result: it never got that far. 20+ lookups, 0 callbacks. "first: err|NO_TEXTURE".

## 5. Current conclusion
- The camera renders fine.
- `RVExtensionGGetR2TTexture` called from `callExtension` (the script thread) gives either nothing or, at most once per session, a texture that is black / "never seen" (frame UINT32_MAX).
- So the engine either:
  - expects a calling context the wiki doesn't describe (render thread, Extension UI `OnDraw`, a feature flag...); or
  - only registers textures created another way; or
  - has a bug.

Changing our DLL further will not help without that information.

## 6. Open questions (what we need Bohemia to answer)
1. **Calling context:** from which thread or context must `RVExtensionGGetR2TTexture` be called for `onResult` to fire? Is calling it from `RVExtensionArgs` (script thread) supported?
2. **Which R2T targets:** does it list targets created by a scripted camera (`cameraEffect [..., "name"]` + `#(argb,w,h,1)r2t(name,1.0)` on a UI control)? Or only engine-owned ones (vehicle PiP, Extension UI)?
3. **One callback only:** why does it answer once per session, and then never again for the same name or for nullptr?
4. **`lastSeenFrameID`:** what does 4294967295 mean? "Never rendered"? And why was the texture we got all zeros?
5. **Lock rules:** must `RVExtensionGLock` be held while calling it, or must it NOT be held? May the callback take the lock?
6. **Visibility:** does an R2T target have to be visible on screen to be rendered and listed? Does Zeus (display 312) stop a control on display 46 from rendering?
7. **Example:** is there an official example of reading an R2T texture from an extension?

Where to ask:
- the Arma 3 Discord (`#extensions` / community dev channels), where Dedmen designed the extension API;
- or the Arma 3 feedback tracker.

Paste section 4.

## 7. What needs fixing / next steps (in order)
1. **Get the contract from Bohemia** (section 6). Nothing else is worth doing until then.
2. If the answer is "call it from the render thread / Extension UI":
   - use `RVExtensionRequestUI` + a `CT_EXTENSION` control, whose `OnDraw` runs with the graphics context;
   - look up the texture there and copy it into our own staging texture;
   - map and write the BMP outside OnDraw.

   Note: Extension UI was "Development-Branch only" on the wiki. Check whether it is in stable now.
3. If the answer is "retain the pointer from the one callback": the 1.3 DLL already does this (`g_tex`, the `grab` command). Re-run `/r2tprobe` and compare the checksums of probe_A..D.
4. If it only works for visible targets: show a small thumbnail during the shot. The mission already escalates 3 px → 9 % → 25 %.
5. When it works:
   - set config `vision.r2t` to `"auto"`;
   - keep the camera alive between shots (today `r2tStop` destroys it after each look and `drop` releases the texture);
   - test in Zeus (display 312) and on foot;
   - measure the FPS cost.

## 8. DLL command reference (v1.3, `"aizeus_r2t" callExtension [...]`)

| Command | Args | Returns |
| --- | --- | --- |
| `version` (string syntax) | | `AIZeusR2T 1.3 lock:1 r2t:1` |
| `frame` | `[name]` | `<lastSeenFrameID>\|w\|h` or `-1` |
| `list` | `[]` | `sync:N async:M requests:R targets: name WxH fF Tms ago; ...` |
| `shot` | `[name, path]` | `ok\|w\|h\|frame\|format\|sum xxxxxxxx` or `err\|...` (uses the retained texture, else one lookup) |
| `grab` | `[path]` | same as shot, retained texture only |
| `result` / `cancel` | `[]` | older async polling |
| `probe` | `[name or "", "lock"\|"nolock"]` | `<callbacks now>\|lock cb/req\|nolock cb/req\|frame F` |
| `mode` | `["lock"\|"nolock"]` | how lookups are made |
| `log` | `[]` | last 48 events: `LOOKUP lock thr=... name=...`, `CB sync thr=... tex=... WxH f=...`, `GRAB ...` |
| `drop` | `[]` | releases the retained texture |

**Formats converted:** R8G8B8A8 (incl. sRGB / typeless), B8G8R8A8 / X8, R10G10B10A2, R16G16B16A16_FLOAT, R11G11B10_FLOAT. MSAA is resolved first. Unknown formats return `err|FORMAT_<n>`.

## 9. How to test again
1. Close Arma.
2. Start `start_v015.bat`. The console should say `R2T camera: DLL installed` (or "up to date").
3. Start Arma and host `AI_ZEUS_TEST_ALTIS_V015`. Make sure PiP is enabled (Options → Video).
4. In the agent console: `/r2tprobe HQ`, then switch to Arma immediately and keep it in front for about 20 s.
5. Read the `/r2tprobe A..D:` lines and the `dll:` log lines. Pictures land in `Agent_V015\shots\`.
6. Safety:
   - If Arma freezes, the lock was not released. That never happened in testing.
   - Set `vision.r2t` to `"never"` and delete `aizeus_r2t_x64.dll` from the Arma 3 folder to remove it completely.
