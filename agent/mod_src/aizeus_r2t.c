/*
 * AI ZEUS R2T camera extension (aizeus_r2t_x64.dll) - V015, "AIZeusR2T 1.0"
 *
 * WHAT: copies a render-to-texture image (the mission's own camera, rendered into the texture "aizeus_r2t") to a
 * BMP file, so the agent can look at a place without touching the host's view.
 *
 * HOW (Arma 3 2.22+, BI wiki "Extensions" > Game Functions): the game EXPORTS functions that an extension looks up
 * by name (FindRVFunction = GetProcAddress on the game module):
 *   RVExtensionGLock          -> RVExtensionGraphicsLockGuard*  (C++ object; vtable[0] = ReleaseLock() const).
 *                                The lock is required for any DirectX call; forgetting ReleaseLock freezes the game.
 *   RVExtensionGGetR2TTexture (name, onResult(ID3D11Texture2D*, SRV*, RTV*, w, h, lastSeenFrameID, name))
 * The texture's device and immediate context come from the texture itself (ID3D11DeviceChild::GetDevice).
 * Under the lock: (resolve MSAA) -> CopyResource into a STAGING texture -> Map -> convert rows to 24-bit BGR -> BMP.
 *
 * SEPARATE from aizeus_x64.dll on purpose: the command bridge never depends on this one. If the game does not export
 * the functions (older than 2.22) every call answers "err|NO_API" and nothing else happens.
 *
 * callExtension (string): "version" -> "AIZeusR2T 1.0 lock:1 r2t:1"
 * callExtension (array):  ["frame", [name]]        -> "<lastSeenFrameID>|<w>|<h>" or "-1"
 *                         ["list", []]             -> "sync:N async:M requests:R targets: name WxH fF Tms ago; ..."
 *                         ["shot", [name, path]]   -> "ok|w|h|frame|format" | "pending" | "err|<why>"
 *                         ["result", []]           -> same as shot once done; "pending|..." while waiting (asks again)
 *                         ["cancel", []]
 *                         ["probe", [name|"", "lock"|"nolock"]] -> "<callbacks now>|lock cb/req|nolock cb/req|frame F"
 *                         ["mode", ["lock"|"nolock"]]          -> how shot / result / frame ask from now on
 * 1.1: callbacks may come during the call (sync) or later from the render thread (async) - both complete the shot.
 *
 * Build: python -m ziglang cc -target x86_64-windows-gnu -shared -O2 -s -o aizeus_r2t_x64.dll aizeus_r2t.c
 */
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <stdarg.h>

#define EXPORT __declspec(dllexport)
#define VERSION_STR "AIZeusR2T 1.3"

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r) { (void)h; (void)reason; (void)r; return TRUE; }

/* ------------------------------------------------------------------ game functions */
typedef void (*ReleaseLockFn)(const void *self);
typedef struct { const ReleaseLockFn *vtbl; } LockGuard;          /* C view of RVExtensionGraphicsLockGuard */
typedef LockGuard *(*GLockFn)(void);
typedef void (*R2TResultFn)(ID3D11Texture2D *tex, ID3D11ShaderResourceView *srv, ID3D11RenderTargetView *rtv,
                            uint32_t w, uint32_t h, uint32_t frame, const char *name);
typedef void (*GetR2TFn)(const char *name, R2TResultFn onResult);

static GLockFn g_lock = NULL;
static GetR2TFn g_getR2T = NULL;
static int g_looked = 0;

static void find_api(void) {
    if (g_looked) return;
    g_looked = 1;
    HMODULE game = GetModuleHandleW(NULL);
    if (!game) return;
    g_lock = (GLockFn)(void *)GetProcAddress(game, "RVExtensionGLock");
    g_getR2T = (GetR2TFn)(void *)GetProcAddress(game, "RVExtensionGGetR2TTexture");
}

/* ------------------------------------------------------------------ helpers */
static void out_str(char *out, unsigned int cap, const char *s) {
    if (!out || cap == 0) return;
    size_t n = strlen(s);
    if (n >= cap) n = cap - 1;
    memcpy(out, s, n);
    out[n] = 0;
}

/* RVExtensionArgs strings arrive escaped: "\"text\"" with inner quotes doubled */
static void unquote(const char *in, char *out, size_t cap) {
    size_t n = strlen(in), j = 0, i = 0;
    if (n >= 2 && in[0] == '"' && in[n - 1] == '"') { i = 1; n -= 1; }
    for (; i < n && j + 1 < cap; i++) {
        if (in[i] == '"' && i + 1 < n && in[i + 1] == '"') i++;
        out[j++] = in[i];
    }
    out[j] = 0;
}

static float half_to_float(uint16_t h) {
    uint32_t s = (h >> 15) & 1, e = (h >> 10) & 0x1f, m = h & 0x3ff, f;
    if (e == 0) {
        if (m == 0) f = s << 31;
        else { e = 127 - 15 + 1; while (!(m & 0x400)) { m <<= 1; e--; } m &= 0x3ff; f = (s << 31) | (e << 23) | (m << 13); }
    } else if (e == 31) f = (s << 31) | 0x7f800000 | (m << 13);
    else f = (s << 31) | ((e + 127 - 15) << 23) | (m << 13);
    float r; memcpy(&r, &f, 4); return r;
}
static uint8_t to8(float v) { if (!(v > 0.f)) return 0; if (v >= 1.f) return 255; return (uint8_t)(v * 255.f + 0.5f); }

/* ------------------------------------------------------------------ one capture
 * The engine may call onResult DURING RVExtensionGGetR2TTexture (sync) or LATER on its own thread (async, e.g. when the
 * render thread next touches the texture). Both are handled: every callback updates the "seen" table, and a pending
 * shot is completed by whichever callback brings its texture. SQF polls "result" until it is done. */
typedef struct {
    char want[128];       /* name asked for */
    char path[1024];      /* BMP file ("" = numbers only) */
    volatile LONG state;  /* 0 idle, 1 waiting, 2 done */
    int ok;
    uint32_t w, h, frame, fmt;
    char err[160];
} Job;
typedef struct { char name[96]; uint32_t w, h, frame; DWORD tick; } Seen;
static Job g_job;
static uint32_t g_lastSum = 0;
static Seen g_seen[16];
static int g_nseen = 0;
static LONG g_sync = 0, g_async = 0, g_requests = 0;
static CRITICAL_SECTION g_cs;
static volatile LONG g_csInit = 0;
static DWORD g_callThread = 0;          /* the thread inside our GetR2T call (0 = none) */

/* 1.3: the texture from a callback is RETAINED (AddRef) and read again later - Arma answers the lookup only once per
 * session, but the texture object it hands over may keep being rendered into. */
static ID3D11Texture2D *g_tex = NULL;
static char g_texName[96] = "";
static uint32_t g_texW = 0, g_texH = 0, g_texFrame = 0;
static char g_log[48][120];
static int g_logN = 0;
static void logf_(const char *fmt, ...) {
    va_list ap; va_start(ap, fmt);
    vsnprintf(g_log[g_logN % 48], 120, fmt, ap);
    va_end(ap);
    g_logN++;
}

static void cs_init(void) {
    if (InterlockedCompareExchange(&g_csInit, 1, 0) == 0) { InitializeCriticalSection(&g_cs); InterlockedExchange(&g_csInit, 2); }
    while (g_csInit != 2) Sleep(0);
}
static int write_bmp(const char *path, const uint8_t *bgr, uint32_t w, uint32_t h) {
    wchar_t wp[1100];
    if (!MultiByteToWideChar(CP_UTF8, 0, path, -1, wp, 1100)) return 0;
    FILE *f = _wfopen(wp, L"wb");
    if (!f) return 0;
    uint32_t row = (w * 3 + 3) & ~3u, size = 54 + row * h;
    uint8_t hd[54] = {0};
    hd[0] = 'B'; hd[1] = 'M';
    memcpy(hd + 2, &size, 4);
    uint32_t off = 54, hsz = 40; memcpy(hd + 10, &off, 4); memcpy(hd + 14, &hsz, 4);
    int32_t iw = (int32_t)w, ih = (int32_t)h; memcpy(hd + 18, &iw, 4); memcpy(hd + 22, &ih, 4);
    uint16_t planes = 1, bpp = 24; memcpy(hd + 26, &planes, 2); memcpy(hd + 28, &bpp, 2);
    uint32_t isz = row * h; memcpy(hd + 34, &isz, 4);
    fwrite(hd, 1, 54, f);
    uint8_t pad[4] = {0};
    for (int32_t y = (int32_t)h - 1; y >= 0; y--) {               /* BMP rows go bottom-up */
        fwrite(bgr + (size_t)y * w * 3, 1, w * 3, f);
        fwrite(pad, 1, row - w * 3, f);
    }
    fclose(f);
    return 1;
}

static void copy_texture(Job *j, ID3D11Texture2D *tex) {
    ID3D11Device *dev = NULL;
    ID3D11DeviceContext *ctx = NULL;
    ID3D11Texture2D *resolved = NULL, *staging = NULL;
    uint8_t *bgr = NULL;
    D3D11_TEXTURE2D_DESC d;
    ID3D11Texture2D_GetDesc(tex, &d);
    j->w = d.Width; j->h = d.Height; j->fmt = (uint32_t)d.Format;
    ID3D11Texture2D_GetDevice(tex, &dev);
    if (!dev) { strcpy(j->err, "NO_DEVICE"); return; }
    ID3D11Device_GetImmediateContext(dev, &ctx);
    if (!ctx) { strcpy(j->err, "NO_CONTEXT"); goto done; }
    ID3D11Texture2D *src = tex;
    if (d.SampleDesc.Count > 1) {                               /* MSAA: resolve to a plain texture first */
        D3D11_TEXTURE2D_DESC r = d;
        r.SampleDesc.Count = 1; r.SampleDesc.Quality = 0; r.Usage = D3D11_USAGE_DEFAULT;
        r.BindFlags = 0; r.CPUAccessFlags = 0; r.MiscFlags = 0; r.MipLevels = 1; r.ArraySize = 1;
        if (FAILED(ID3D11Device_CreateTexture2D(dev, &r, NULL, &resolved))) { strcpy(j->err, "RESOLVE_CREATE"); goto done; }
        ID3D11DeviceContext_ResolveSubresource(ctx, (ID3D11Resource *)resolved, 0, (ID3D11Resource *)tex, 0, d.Format);
        src = resolved;
    }
    D3D11_TEXTURE2D_DESC s = d;
    s.SampleDesc.Count = 1; s.SampleDesc.Quality = 0; s.Usage = D3D11_USAGE_STAGING; s.BindFlags = 0;
    s.CPUAccessFlags = D3D11_CPU_ACCESS_READ; s.MiscFlags = 0; s.MipLevels = 1; s.ArraySize = 1;
    if (FAILED(ID3D11Device_CreateTexture2D(dev, &s, NULL, &staging))) { strcpy(j->err, "STAGING_CREATE"); goto done; }
    ID3D11DeviceContext_CopySubresourceRegion(ctx, (ID3D11Resource *)staging, 0, 0, 0, 0, (ID3D11Resource *)src, 0, NULL);
    D3D11_MAPPED_SUBRESOURCE m;
    if (FAILED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &m))) { strcpy(j->err, "MAP"); goto done; }
    bgr = (uint8_t *)malloc((size_t)d.Width * d.Height * 3);
    int known = 1;
    if (bgr) {
        for (uint32_t y = 0; y < d.Height && known; y++) {
            const uint8_t *row = (const uint8_t *)m.pData + (size_t)y * m.RowPitch;
            uint8_t *o = bgr + (size_t)y * d.Width * 3;
            for (uint32_t x = 0; x < d.Width; x++, o += 3) {
                switch (d.Format) {
                    case DXGI_FORMAT_R8G8B8A8_UNORM: case DXGI_FORMAT_R8G8B8A8_UNORM_SRGB: case DXGI_FORMAT_R8G8B8A8_TYPELESS:
                        o[0] = row[x * 4 + 2]; o[1] = row[x * 4 + 1]; o[2] = row[x * 4 + 0]; break;
                    case DXGI_FORMAT_B8G8R8A8_UNORM: case DXGI_FORMAT_B8G8R8A8_UNORM_SRGB: case DXGI_FORMAT_B8G8R8A8_TYPELESS:
                    case DXGI_FORMAT_B8G8R8X8_UNORM: case DXGI_FORMAT_B8G8R8X8_UNORM_SRGB:
                        o[0] = row[x * 4 + 0]; o[1] = row[x * 4 + 1]; o[2] = row[x * 4 + 2]; break;
                    case DXGI_FORMAT_R10G10B10A2_UNORM: {
                        uint32_t v; memcpy(&v, row + x * 4, 4);
                        o[2] = (uint8_t)((v & 0x3ff) >> 2); o[1] = (uint8_t)(((v >> 10) & 0x3ff) >> 2); o[0] = (uint8_t)(((v >> 20) & 0x3ff) >> 2);
                    } break;
                    case DXGI_FORMAT_R16G16B16A16_FLOAT: {
                        uint16_t c[4]; memcpy(c, row + x * 8, 8);
                        o[2] = to8(half_to_float(c[0])); o[1] = to8(half_to_float(c[1])); o[0] = to8(half_to_float(c[2]));
                    } break;
                    case DXGI_FORMAT_R11G11B10_FLOAT: {
                        uint32_t v; memcpy(&v, row + x * 4, 4);
                        /* 6-bit mantissa / 5-bit exponent floats: approximate via the half converter */
                        uint16_t r = (uint16_t)(((v & 0x7ff) << 4)), g = (uint16_t)((((v >> 11) & 0x7ff) << 4)), b = (uint16_t)((((v >> 22) & 0x3ff) << 5));
                        o[2] = to8(half_to_float(r)); o[1] = to8(half_to_float(g)); o[0] = to8(half_to_float(b));
                    } break;
                    default: known = 0; break;
                }
            }
        }
    }
    ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)staging, 0);
    if (!bgr) { strcpy(j->err, "NO_MEMORY"); goto done; }
    if (!known) { snprintf(j->err, sizeof j->err, "FORMAT_%u", (unsigned)d.Format); goto done; }
    {
        uint32_t sum = 2166136261u;
        size_t n = (size_t)d.Width * d.Height * 3;
        for (size_t k = 0; k < n; k += 97) { sum ^= bgr[k]; sum *= 16777619u; }
        g_lastSum = sum;
    }
    if (!write_bmp(j->path, bgr, d.Width, d.Height)) { strcpy(j->err, "WRITE_FILE"); goto done; }
    j->ok = 1;
done:
    if (bgr) free(bgr);
    if (staging) ID3D11Texture2D_Release(staging);
    if (resolved) ID3D11Texture2D_Release(resolved);
    if (ctx) ID3D11DeviceContext_Release(ctx);
    if (dev) ID3D11Device_Release(dev);
}

static void on_result(ID3D11Texture2D *tex, ID3D11ShaderResourceView *srv, ID3D11RenderTargetView *rtv,
                      uint32_t w, uint32_t h, uint32_t frame, const char *name) {
    (void)srv; (void)rtv;
    cs_init();
    EnterCriticalSection(&g_cs);
    int sync = GetCurrentThreadId() == g_callThread;
    if (sync) g_sync++; else g_async++;
    const char *nm = name ? name : "?";
    logf_("CB %s thr=%lu name=%s tex=%p %ux%u f=%u", sync ? "sync" : "ASYNC", (unsigned long)GetCurrentThreadId(), nm, (void *)tex, w, h, frame);
    int i;
    for (i = 0; i < g_nseen; i++) if (_stricmp(g_seen[i].name, nm) == 0) break;
    if (i == g_nseen && g_nseen < 16) { g_nseen++; snprintf(g_seen[i].name, sizeof g_seen[i].name, "%s", nm); }
    if (i < 16) { g_seen[i].w = w; g_seen[i].h = h; g_seen[i].frame = frame; g_seen[i].tick = GetTickCount(); }
    /* keep our own reference to the texture of the name we want (no GPU work here) */
    if (tex && _stricmp(nm, "aizeus_r2t") == 0) {
        if (g_tex != tex) {
            ID3D11Texture2D_AddRef(tex);
            if (g_tex) ID3D11Texture2D_Release(g_tex);
            g_tex = tex;
        }
        snprintf(g_texName, sizeof g_texName, "%s", nm);
        g_texW = w; g_texH = h; g_texFrame = frame;
    }
    if (g_job.state == 1 && (!g_job.want[0] || _stricmp(g_job.want, nm) == 0)) {
        g_job.w = w; g_job.h = h; g_job.frame = frame;
        g_job.state = 3;                      /* 3 = texture known, copy it outside the callback */
    }
    LeaveCriticalSection(&g_cs);
}

/* one request to the engine. g_useLock: 1 = under the graphics lock (as the wiki says for DirectX work), 0 = without
 * (in case the engine's own function takes the same lock and silently gives up when we already hold it). The probe
 * counts callbacks per mode so one test run shows which works. */
static volatile LONG g_useLock = 1;
static LONG g_cbLock = 0, g_cbNoLock = 0, g_reqLock = 0, g_reqNoLock = 0;
static int request_mode(const char *name, int useLock) {
    find_api();
    if (!g_getR2T || !g_lock) return 0;
    LONG before = g_sync + g_async;
    logf_("LOOKUP %s thr=%lu name=%s", useLock ? "lock" : "nolock", (unsigned long)GetCurrentThreadId(), name ? name : "(all)");
    LockGuard *lk = useLock ? g_lock() : NULL;
    g_callThread = GetCurrentThreadId();
    g_getR2T(name, on_result);
    g_callThread = 0;
    if (lk && lk->vtbl && lk->vtbl[0]) lk->vtbl[0](lk);          /* ReleaseLock() - never skip */
    InterlockedIncrement(&g_requests);
    LONG got = (g_sync + g_async) - before;
    if (useLock) { g_reqLock++; g_cbLock += got; } else { g_reqNoLock++; g_cbNoLock += got; }
    return 1;
}
static int request(const char *name) { return request_mode(name, (int)g_useLock); }

/* copy the retained texture to a BMP under the graphics lock; checksum lets SQF tell whether the picture changed */
static void grab(Job *j) {
    if (!g_tex) { strcpy(j->err, "NO_TEXTURE (Arma has not handed one over yet)"); return; }
    LockGuard *lk = g_lock ? g_lock() : NULL;
    copy_texture(j, g_tex);
    if (lk && lk->vtbl && lk->vtbl[0]) lk->vtbl[0](lk);
    logf_("GRAB tex=%p %s %s", (void *)g_tex, j->ok ? "ok" : "fail", j->err);
}

static void job_result(char *buf, size_t cap) {
    if (g_job.err[0]) snprintf(buf, cap, "err|%s", g_job.err);
    else if (!g_job.ok) snprintf(buf, cap, "err|COPY_FAILED");
    else snprintf(buf, cap, "ok|%u|%u|%u|%u|sum %08x", g_job.w, g_job.h, g_job.frame, g_job.fmt, g_lastSum);
}

/* ------------------------------------------------------------------ exports */
EXPORT void __stdcall RVExtensionVersion(char *output, unsigned int outputSize) { out_str(output, outputSize, VERSION_STR); }

EXPORT void __stdcall RVExtension(char *output, unsigned int outputSize, const char *function) {
    char buf[200];
    if (function && strcmp(function, "version") == 0) {
        find_api();
        snprintf(buf, sizeof buf, "%s lock:%d r2t:%d", VERSION_STR, g_lock != NULL, g_getR2T != NULL);
        out_str(output, outputSize, buf);
        return;
    }
    out_str(output, outputSize, "err|use the array syntax");
}

EXPORT int __stdcall RVExtensionArgs(char *output, unsigned int outputSize, const char *function, const char **argv, unsigned int argc) {
    char name[128] = "", path[1024] = "", buf[2200];
    cs_init();
    if (argc > 0) unquote(argv[0], name, sizeof name);
    if (argc > 1) unquote(argv[1], path, sizeof path);
    find_api();
    if (!g_getR2T || !g_lock) { out_str(output, outputSize, "err|NO_API (game older than 2.22?)"); return 1; }
    if (strcmp(function, "frame") == 0) {
        request(name[0] ? name : NULL);
        EnterCriticalSection(&g_cs);
        int i, f = -1;
        for (i = 0; i < g_nseen; i++) if (_stricmp(g_seen[i].name, name) == 0) { f = i; break; }
        if (f < 0) snprintf(buf, sizeof buf, "-1");
        else snprintf(buf, sizeof buf, "%u|%u|%u", g_seen[f].frame, g_seen[f].w, g_seen[f].h);
        LeaveCriticalSection(&g_cs);
    } else if (strcmp(function, "list") == 0) {
        request(NULL);
        EnterCriticalSection(&g_cs);
        size_t n = (size_t)snprintf(buf, sizeof buf, "sync:%ld async:%ld requests:%ld targets:", g_sync, g_async, g_requests);
        for (int i = 0; i < g_nseen && n + 120 < sizeof buf; i++)
            n += (size_t)snprintf(buf + n, sizeof buf - n, " %s %ux%u f%u %lums ago;", g_seen[i].name, g_seen[i].w, g_seen[i].h,
                                  g_seen[i].frame, (unsigned long)(GetTickCount() - g_seen[i].tick));
        LeaveCriticalSection(&g_cs);
    } else if (strcmp(function, "shot") == 0 || strcmp(function, "grab") == 0) {
        /* shot [name, path] / grab [path]: copy the retained texture; if none yet, look it up first (Arma answers once) */
        const char *pth = strcmp(function, "grab") == 0 ? name : path;
        if (!pth[0]) { out_str(output, outputSize, "err|need a path"); return 1; }
        EnterCriticalSection(&g_cs);
        memset(&g_job, 0, sizeof g_job);
        snprintf(g_job.want, sizeof g_job.want, "aizeus_r2t");
        snprintf(g_job.path, sizeof g_job.path, "%s", pth);
        int have = g_tex != NULL;
        g_job.state = have ? 3 : 1;
        LeaveCriticalSection(&g_cs);
        if (!have) request("aizeus_r2t");
        if (g_job.state == 3 && g_tex) {
            g_job.w = g_texW; g_job.h = g_texH; g_job.frame = g_texFrame;
            grab(&g_job);
            g_job.state = 0;
            job_result(buf, sizeof buf);
        } else {
            g_job.state = 0;
            snprintf(buf, sizeof buf, "err|NO_TEXTURE (lookup gave nothing: sync:%ld async:%ld)", g_sync, g_async);
        }
    } else if (strcmp(function, "log") == 0) {
        size_t n = 0; buf[0] = 0;
        int start = g_logN > 48 ? g_logN - 48 : 0;
        for (int i = start; i < g_logN && n + 130 < sizeof buf; i++) n += (size_t)snprintf(buf + n, sizeof buf - n, "%s\n", g_log[i % 48]);
    } else if (strcmp(function, "drop") == 0) {
        EnterCriticalSection(&g_cs);
        if (g_tex) { ID3D11Texture2D_Release(g_tex); g_tex = NULL; }
        LeaveCriticalSection(&g_cs);
        snprintf(buf, sizeof buf, "ok");
    } else if (strcmp(function, "probe") == 0) {
        /* ["probe", [name or "", "lock"|"nolock"]] -> callbacks this call + totals per mode */
        LONG before = g_sync + g_async;
        request_mode(name[0] ? name : NULL, strcmp(path, "nolock") != 0);
        EnterCriticalSection(&g_cs);
        int f = -1;
        for (int i = 0; i < g_nseen; i++) if (_stricmp(g_seen[i].name, name[0] ? name : g_seen[i].name) == 0) { f = i; break; }
        snprintf(buf, sizeof buf, "%ld|lock %ld/%ld|nolock %ld/%ld|frame %ld", (g_sync + g_async) - before, g_cbLock, g_reqLock,
                 g_cbNoLock, g_reqNoLock, f < 0 ? -1L : (long)g_seen[f].frame);
        LeaveCriticalSection(&g_cs);
    } else if (strcmp(function, "mode") == 0) {
        /* ["mode", ["lock"|"nolock"]] - how shot / result / frame ask from now on */
        InterlockedExchange(&g_useLock, strcmp(name, "nolock") != 0);
        snprintf(buf, sizeof buf, "ok|%s", g_useLock ? "lock" : "nolock");
    } else if (strcmp(function, "cancel") == 0) {
        EnterCriticalSection(&g_cs);
        g_job.state = 0;
        LeaveCriticalSection(&g_cs);
        snprintf(buf, sizeof buf, "ok");
    } else {
        snprintf(buf, sizeof buf, "err|unknown command '%s'", function);
    }
    out_str(output, outputSize, buf);
    return 0;
}
