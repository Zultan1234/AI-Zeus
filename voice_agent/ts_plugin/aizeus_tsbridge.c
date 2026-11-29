/*
 * AI Zeus TeamSpeak 3 bridge plugin (Voice Agent V003).
 *
 * Install it ONLY in the bot's own TeamSpeak 3 client (a second, portable install) - not in the client you play with.
 *
 * OUT  (players -> Voice Agent): every other client's voice, per client, as it is played (only while they transmit),
 *       sent to 127.0.0.1:40571 as UDP packets:  "AZV1" type=1 ch clientID samples nick[32] pcm16 mono 48 kHz
 *       talk start/stop:                          "AZV1" type=2 status clientID 0 nick[32]
 *       hello / heartbeat (every 2 s):            "AZV1" type=3/4 connected myClientID 0 nick[32]
 * IN   (Voice Agent -> players): 48 kHz mono pcm16 on 127.0.0.1:40572 ("AZV1" type=10 samples pcm...) is played into
 *       the bot's microphone stream and transmitted. When there is nothing to say, nothing is sent.
 *       V004: "AZV1" type=12 + nicknames (one per line) = whisper the next line ONLY to those clients (an NPC heard within
 *       10 m); answered with "AZV1" type=5 a=<clients found> on 40571. "AZV1" type=13 = talk to the channel again. The
 *       whisper list is also cleared by itself once the line has played.
 *       Set the bot client to "Continuous Transmission" (Settings > Options > Capture) so injected audio is never gated.
 */
#if defined(WIN32) || defined(__WIN32__) || defined(_WIN32)
#include <winsock2.h>
#include <windows.h>
#define EXPORT __declspec(dllexport)
#else
#error "Windows only"
#endif
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "teamspeak/public_definitions.h"
#include "teamspeak/public_errors.h"
#include "ts3_functions.h"
#include "plugin_definitions.h"

#ifndef API_VERSION
#define API_VERSION 26  /* TS3 client 3.6.x; build with -DAPI_VERSION=24 and the API-24 SDK headers for 3.5.x clients */
#endif
#define PORT_OUT 40571
#define PORT_IN 40572
#define RING (48000 * 90)

static struct TS3Functions ts3;
static SOCKET s_out = INVALID_SOCKET, s_in = INVALID_SOCKET;
static struct sockaddr_in dst;
static CRITICAL_SECTION cs;
static short ring[RING];
static int r_head = 0, r_tail = 0;
static HANDLE th = NULL;
static volatile LONG running = 0;
static char nicks[65536][32];
static char* plugin_id = NULL;
static volatile LONG whisper_on = 0, had_audio = 0;
static volatile DWORD whisper_t = 0, last_audio = 0;

EXPORT const char* ts3plugin_name() { return "AI Zeus Voice Bridge"; }
EXPORT const char* ts3plugin_version() { return "1.1 (V004)"; }
EXPORT int ts3plugin_apiVersion() { return API_VERSION; }
EXPORT const char* ts3plugin_author() { return "AI Zeus"; }
EXPORT const char* ts3plugin_description() {
    return "Bridges this client's audio to AI Zeus Voice Agent V004 (localhost UDP 40571/40572). Install only in the bot's client.";
}
EXPORT void ts3plugin_setFunctionPointers(const struct TS3Functions funcs) { ts3 = funcs; }
EXPORT int ts3plugin_requestAutoload() { return 1; }
EXPORT int ts3plugin_offersConfigure() { return PLUGIN_OFFERS_NO_CONFIGURE; }
EXPORT void ts3plugin_registerPluginID(const char* id) {
    size_t n = strlen(id) + 1;
    plugin_id = (char*)malloc(n);
    if (plugin_id) memcpy(plugin_id, id, n);
}
EXPORT void ts3plugin_freeMemory(void* data) { free(data); }

static void send_pkt(const char* buf, int len) {
    if (s_out != INVALID_SOCKET) sendto(s_out, buf, len, 0, (struct sockaddr*)&dst, sizeof(dst));
}

static const char* nick_of(uint64 sch, anyID cid, int refresh) {
    if (refresh || nicks[cid][0] == 0) {
        char* n = NULL;
        if (ts3.getClientVariableAsString(sch, cid, CLIENT_NICKNAME, &n) == ERROR_ok && n) {
            strncpy(nicks[cid], n, 31);
            nicks[cid][31] = 0;
            ts3.freeMemory(n);
        }
    }
    return nicks[cid];
}

static void header(char* b, unsigned char type, unsigned char a, unsigned short cid, unsigned short n, const char* nick) {
    memcpy(b, "AZV1", 4);
    b[4] = (char)type;
    b[5] = (char)a;
    memcpy(b + 6, &cid, 2);
    memcpy(b + 8, &n, 2);
    memset(b + 10, 0, 32);
    if (nick) strncpy(b + 10, nick, 31);
}

static void status_pkt(unsigned char type) {
    uint64 sch = ts3.getCurrentServerConnectionHandlerID();
    int st = 0;
    anyID me = 0;
    char b[42];
    if (sch) {
        ts3.getConnectionStatus(sch, &st);
        if (st == STATUS_CONNECTION_ESTABLISHED) ts3.getClientID(sch, &me);
    }
    header(b, type, (unsigned char)(st == STATUS_CONNECTION_ESTABLISHED), me, 0, me ? nick_of(sch, me, 0) : "");
    send_pkt(b, sizeof(b));
}

static void whisper_clear(void) {
    uint64 sch = ts3.getCurrentServerConnectionHandlerID();
    if (sch) ts3.requestClientSetWhisperList(sch, 0, NULL, NULL, NULL);
    whisper_on = 0;
}

/* nicknames separated by new lines -> whisper list of the matching clients; answers how many were found */
static void whisper_to(const char* list, int len) {
    uint64 sch = ts3.getCurrentServerConnectionHandlerID();
    anyID* ids = NULL;
    anyID want[33];
    int n = 0;
    char b[42];
    char names[2048];
    if (len > (int)sizeof(names) - 1) len = sizeof(names) - 1;
    memcpy(names, list, len);
    names[len] = 0;
    if (sch && ts3.getClientList(sch, &ids) == ERROR_ok && ids) {
        anyID me = 0;
        ts3.getClientID(sch, &me);
        for (int i = 0; ids[i] && n < 32; i++) {
            char* nick = NULL;
            if (ids[i] == me) continue;
            if (ts3.getClientVariableAsString(sch, ids[i], CLIENT_NICKNAME, &nick) != ERROR_ok || !nick) continue;
            char* line = names;
            while (line && *line) {
                char* nl = strchr(line, '\n');
                size_t ln = nl ? (size_t)(nl - line) : strlen(line);
                if (ln > 0 && strlen(nick) == ln && _strnicmp(nick, line, ln) == 0) {
                    want[n++] = ids[i];
                    break;
                }
                line = nl ? nl + 1 : NULL;
            }
            ts3.freeMemory(nick);
        }
        ts3.freeMemory(ids);
    }
    want[n] = 0;
    if (n > 0) {
        ts3.requestClientSetWhisperList(sch, 0, NULL, want, NULL);
        whisper_on = 1;
        had_audio = 0;
        whisper_t = GetTickCount();
    }
    header(b, 5, (unsigned char)n, 0, (unsigned short)n, "");
    send_pkt(b, sizeof(b));
}

static DWORD WINAPI rx_loop(LPVOID arg) {
    static char buf[65536];
    DWORD last = GetTickCount();
    (void)arg;
    while (running) {
        fd_set fs;
        struct timeval tv = {0, 200000};
        FD_ZERO(&fs);
        FD_SET(s_in, &fs);
        if (select(0, &fs, NULL, NULL, &tv) > 0) {
            int n = recv(s_in, buf, sizeof(buf), 0);
            if (n >= 10 && memcmp(buf, "AZV1", 4) == 0) {
                if (buf[4] == 10) {
                    int samples = (n - 10) / 2;
                    short* pcm = (short*)(buf + 10);
                    EnterCriticalSection(&cs);
                    for (int i = 0; i < samples; i++) {
                        int nx = (r_head + 1) % RING;
                        if (nx == r_tail) break;         /* full: drop the rest */
                        ring[r_head] = pcm[i];
                        r_head = nx;
                    }
                    LeaveCriticalSection(&cs);
                } else if (buf[4] == 11) {               /* stop talking now */
                    EnterCriticalSection(&cs);
                    r_tail = r_head;
                    LeaveCriticalSection(&cs);
                } else if (buf[4] == 12) {               /* whisper the next line to these nicknames */
                    whisper_to(buf + 10, n - 10);
                } else if (buf[4] == 13) {               /* back to the channel */
                    whisper_clear();
                }
            }
        }
        if (whisper_on) {                            /* the line has played (or never came): talk to the channel again */
            int empty;
            EnterCriticalSection(&cs);
            empty = (r_head == r_tail);
            LeaveCriticalSection(&cs);
            if (empty && ((had_audio && GetTickCount() - last_audio > 600) || (!had_audio && GetTickCount() - whisper_t > 8000)))
                whisper_clear();
        }
        if (GetTickCount() - last > 2000) {
            status_pkt(4);
            last = GetTickCount();
        }
    }
    return 0;
}

EXPORT int ts3plugin_init() {
    WSADATA w;
    struct sockaddr_in me;
    int big = 4 * 1024 * 1024;
    InitializeCriticalSection(&cs);
    memset(nicks, 0, sizeof(nicks));
    if (WSAStartup(MAKEWORD(2, 2), &w) != 0) return 1;
    s_out = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    s_in = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (s_out == INVALID_SOCKET || s_in == INVALID_SOCKET) return 1;
    memset(&dst, 0, sizeof(dst));
    dst.sin_family = AF_INET;
    dst.sin_port = htons(PORT_OUT);
    dst.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    memset(&me, 0, sizeof(me));
    me.sin_family = AF_INET;
    me.sin_port = htons(PORT_IN);
    me.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    setsockopt(s_in, SOL_SOCKET, SO_RCVBUF, (const char*)&big, sizeof(big));
    if (bind(s_in, (struct sockaddr*)&me, sizeof(me)) != 0) {
        if (ts3.logMessage) ts3.logMessage("AI Zeus bridge: port 40572 busy - is the plugin loaded in two clients?", LogLevel_WARNING, "AIZeus", 0);
    }
    running = 1;
    th = CreateThread(NULL, 0, rx_loop, NULL, 0, NULL);
    status_pkt(3);
    return 0;
}

EXPORT void ts3plugin_shutdown() {
    running = 0;
    if (th) {
        WaitForSingleObject(th, 1500);
        CloseHandle(th);
        th = NULL;
    }
    if (s_in != INVALID_SOCKET) closesocket(s_in);
    if (s_out != INVALID_SOCKET) closesocket(s_out);
    s_in = s_out = INVALID_SOCKET;
    WSACleanup();
    DeleteCriticalSection(&cs);
    if (plugin_id) {
        free(plugin_id);
        plugin_id = NULL;
    }
}

EXPORT void ts3plugin_onConnectStatusChangeEvent(uint64 sch, int newStatus, unsigned int errorNumber) {
    (void)sch; (void)errorNumber;
    if (newStatus == STATUS_CONNECTION_ESTABLISHED) {
        /* the agent's voice must reach the players untouched: no noise gate, no denoiser, no AGC, no echo cancelling */
        ts3.setPreProcessorConfigValue(sch, "vad", "false");
        ts3.setPreProcessorConfigValue(sch, "denoise", "false");
        ts3.setPreProcessorConfigValue(sch, "agc", "false");
        ts3.setPreProcessorConfigValue(sch, "echo_canceling", "false");
    }
    if (newStatus == STATUS_CONNECTION_ESTABLISHED || newStatus == STATUS_DISCONNECTED) status_pkt(3);
}

EXPORT void ts3plugin_onTalkStatusChangeEvent(uint64 sch, int status, int isReceivedWhisper, anyID cid) {
    anyID me = 0;
    char b[42];
    (void)isReceivedWhisper;
    if (ts3.getClientID(sch, &me) == ERROR_ok && cid == me) return;
    header(b, 2, (unsigned char)(status == STATUS_TALKING), cid, 0, nick_of(sch, cid, status == STATUS_TALKING));
    send_pkt(b, sizeof(b));
}

/* every other client's voice, before mixing - only while that client transmits */
EXPORT void ts3plugin_onEditPlaybackVoiceDataEvent(uint64 sch, anyID cid, short* samples, int sampleCount, int channels) {
    static char b[42 + 2 * 4800];
    short* out = (short*)(b + 42);
    int n = sampleCount > 4800 ? 4800 : sampleCount;
    if (channels < 1) return;
    for (int i = 0; i < n; i++) {
        int acc = 0;
        for (int c = 0; c < channels; c++) acc += samples[i * channels + c];
        out[i] = (short)(acc / channels);
    }
    /* the bot is a listener: nothing is played out of its speakers (you won't hear yourself twice) */
    memset(samples, 0, (size_t)sampleCount * channels * sizeof(short));
    header(b, 1, (unsigned char)channels, cid, (unsigned short)n, nick_of(sch, cid, 0));
    send_pkt(b, 42 + 2 * n);
}

/* the bot's own microphone stream: replaced by what the agent says; silence = nothing is sent */
EXPORT void ts3plugin_onEditCapturedVoiceDataEvent(uint64 sch, short* samples, int sampleCount, int channels, int* edited) {
    int have;
    (void)sch;
    EnterCriticalSection(&cs);
    have = (r_head - r_tail + RING) % RING;
    if (have == 0) {
        LeaveCriticalSection(&cs);
        for (int i = 0; i < sampleCount * channels; i++) samples[i] = 0;
        *edited = (*edited | 1) & ~2;                    /* changed, and do NOT send */
        return;
    }
    for (int i = 0; i < sampleCount; i++) {
        short v = 0;
        if (r_tail != r_head) {
            v = ring[r_tail];
            r_tail = (r_tail + 1) % RING;
        }
        for (int c = 0; c < channels; c++) samples[i * channels + c] = v;
    }
    LeaveCriticalSection(&cs);
    had_audio = 1;
    last_audio = GetTickCount();
    *edited |= 1 | 2;                                    /* changed, and send it */
}

/* belt and braces: the bot's speakers stay silent at every stage of TeamSpeak's playback chain */
EXPORT void ts3plugin_onEditPostProcessVoiceDataEvent(uint64 sch, anyID cid, short* samples, int sampleCount, int channels,
                                                      const unsigned int* channelSpeakerArray, unsigned int* channelFillMask) {
    (void)sch; (void)cid; (void)channelSpeakerArray;
    memset(samples, 0, (size_t)sampleCount * channels * sizeof(short));
    if (channelFillMask) *channelFillMask = 0;
}

EXPORT void ts3plugin_onEditMixedPlaybackVoiceDataEvent(uint64 sch, short* samples, int sampleCount, int channels,
                                                        const unsigned int* channelSpeakerArray, unsigned int* channelFillMask) {
    (void)sch; (void)channelSpeakerArray;
    memset(samples, 0, (size_t)sampleCount * channels * sizeof(short));
    if (channelFillMask) *channelFillMask = 0;
}
