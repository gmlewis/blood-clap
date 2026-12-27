/*
 * CLAP Harness native engine: loads any CLAP 1.x plugin bundle with dlopen, hosts it with a
 * minimal but complete host (audio-ports, note-ports, params, state, latency/tail, thread-check,
 * host callbacks), and renders its audio output in real time through CoreAudio's AudioQueue
 * (macOS) or ALSA (Linux).
 *
 * The Blood UI calls the small `hx_*` C ABI below; no Blood code runs on the audio thread.
 * One plugin instance is open at a time.
 */
#define _POSIX_C_SOURCE 200809L

#include <dirent.h>
#include <dlfcn.h>
#include <math.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#ifdef __APPLE__
#include <AudioToolbox/AudioToolbox.h>
#else
#include <alsa/asoundlib.h>
#include <time.h>
#endif

#include "clap/clap.h"

#define HX_BLOCK_FRAMES 512u
#define HX_AQ_BUFFERS 3u
#define HX_MAX_PORTS 8u
#define HX_MAX_PARAMS 512u
#define HX_Q_CAP 512u
#define HX_MAX_EVENTS 64u
#define HX_DEFAULT_SR 48000.0

typedef struct {
   uint32_t id;
   uint32_t flags;
   double min_value;
   double max_value;
   double default_value;
   double value;
   char name[256];
   char module[1024];
} hx_param_t;

typedef struct {
   uint16_t type;
   int32_t key;
   double double_value; /* velocity or param value */
   uint32_t param_id;
} hx_pending_t;

/* ---- library (dlopen'd bundle) ---- */
static void *g_dl = NULL;
static const clap_plugin_entry_t *g_entry = NULL;
static const clap_plugin_factory_t *g_factory = NULL;
static uint32_t g_plugin_count = 0u;
static bool g_entry_inited = false;
static char g_bundle_path[2048] = {0};
static char g_macho_path[2048] = {0};

/* ---- open plugin instance ---- */
static clap_host_t g_host;
static const clap_plugin_t *g_plugin = NULL;
static bool g_active = false;
static bool g_processing = false;
static const clap_plugin_audio_ports_t *g_audio_ports_ext = NULL;
static const clap_plugin_note_ports_t *g_note_ports_ext = NULL;
static const clap_plugin_params_t *g_params_ext = NULL;
static const clap_plugin_state_t *g_state_ext = NULL;
static const clap_plugin_latency_t *g_latency_ext = NULL;
static const clap_plugin_tail_t *g_tail_ext = NULL;
static const clap_plugin_gui_t *g_gui_ext = NULL;
static bool g_gui_created = false;
static bool g_gui_visible = false;
static atomic_int g_gui_show_requested = 0;
static atomic_int g_gui_hide_requested = 0;
static bool g_use_midi_notes = false;
static bool g_note_input = false;
static uint32_t g_in_port_count = 0u;
static uint32_t g_out_port_count = 0u;
static uint32_t g_in_ch[HX_MAX_PORTS];
static uint32_t g_out_ch[HX_MAX_PORTS];
static uint32_t g_param_count = 0u;
static hx_param_t g_params[HX_MAX_PARAMS];
static double g_sample_rate = HX_DEFAULT_SR;
static int64_t g_sample_time = 0;

void hx_close(void); /* defined below; hx_load resets first */

/* ---- audio buffers (allocated per open plugin) ---- */
static float *g_out_buf[HX_MAX_PORTS][2];
static float *g_out_extra_buf = NULL;
static float **g_out_ptrs[HX_MAX_PORTS];
static float *g_in_buf = NULL;
static float **g_in_ptrs[HX_MAX_PORTS];
static float g_sine_phase = 0.0f;
static int g_tone_on = 1;

/* ---- shared state ---- */
static pthread_mutex_t g_q_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_plugin_lock = PTHREAD_MUTEX_INITIALIZER;
static hx_pending_t g_queue[HX_Q_CAP];
static uint32_t g_q_head = 0u;
static uint32_t g_q_tail = 0u;
static atomic_int g_restart_requested = 0;
static atomic_int g_callback_requested = 0;
static atomic_int g_reset_requested = 0;
static atomic_int g_params_dirty = 0;
static atomic_uint g_process_errors = 0u;
static _Atomic float g_volume;
static _Atomic float g_peak;
static _Thread_local bool t_audio_thread = false;

/* ---- audio output (AudioQueue on macOS, ALSA on Linux) ---- */
#ifdef __APPLE__
static AudioQueueRef g_aq = NULL;
static AudioQueueBufferRef g_aq_buffers[HX_AQ_BUFFERS];
#else
static snd_pcm_t *g_pcm = NULL;
static pthread_t g_audio_tid;
static bool g_audio_thread_started = false;
static atomic_int g_audio_stop = 0;
#endif
static bool g_audio_running = false;

/* ------------------------------------------------------------------ */
/* helpers                                                            */

static void hx_err(uint8_t *err, size_t cap, const char *fmt, ...) {
   if (!err || cap == 0u) return;
   va_list ap;
   va_start(ap, fmt);
   int n = vsnprintf((char *)err, cap, fmt, ap);
   va_end(ap);
   if (n < 0) err[0] = 0;
}

static int hx_copy(const char *src, uint8_t *out, size_t cap) {
   if (!src) src = "";
   size_t len = strlen(src);
   if (out && cap > 0u) {
      size_t take = len < cap ? len : cap;
      memcpy(out, src, take);
      return (int)take;
   }
   return 0;
}

static void q_push(hx_pending_t ev) {
   pthread_mutex_lock(&g_q_lock);
   uint32_t next = (g_q_tail + 1u) % HX_Q_CAP;
   if (next == g_q_head) g_q_head = (g_q_head + 1u) % HX_Q_CAP; /* drop oldest when full */
   g_queue[g_q_tail] = ev;
   g_q_tail = next;
   pthread_mutex_unlock(&g_q_lock);
}

static void q_clear(void) {
   pthread_mutex_lock(&g_q_lock);
   g_q_head = 0u;
   g_q_tail = 0u;
   pthread_mutex_unlock(&g_q_lock);
}

static double clamp_d(double v, double lo, double hi) {
   if (!(v > lo)) return lo; /* NaN -> lo */
   if (v > hi) return hi;
   return v;
}

/* ------------------------------------------------------------------ */
/* host callbacks                                                     */

static void CLAP_ABI host_params_rescan(const clap_host_t *host, clap_param_rescan_flags flags) {
   (void)host;
   (void)flags;
   atomic_store(&g_params_dirty, 1);
}
static void CLAP_ABI host_params_clear(const clap_host_t *host, clap_id param_id, clap_param_clear_flags flags) {
   (void)host;
   (void)param_id;
   (void)flags;
}
static void CLAP_ABI host_params_request_flush(const clap_host_t *host) {
   (void)host;
}
static const clap_host_params_t g_host_params = {
   host_params_rescan,
   host_params_clear,
   host_params_request_flush,
};

static void CLAP_ABI host_state_mark_dirty(const clap_host_t *host) {
   (void)host;
}
static const clap_host_state_t g_host_state = { host_state_mark_dirty };

static void CLAP_ABI host_latency_changed(const clap_host_t *host) {
   (void)host;
}
static const clap_host_latency_t g_host_latency = { host_latency_changed };

static void CLAP_ABI host_tail_changed(const clap_host_t *host) {
   (void)host;
}
static const clap_host_tail_t g_host_tail = { host_tail_changed };

static uint32_t CLAP_ABI host_note_ports_supported_dialects(const clap_host_t *host) {
   (void)host;
   return CLAP_NOTE_DIALECT_CLAP | CLAP_NOTE_DIALECT_MIDI;
}
static void CLAP_ABI host_note_ports_rescan(const clap_host_t *host, uint32_t flags) {
   (void)host;
   (void)flags;
}
static const clap_host_note_ports_t g_host_note_ports = {
   host_note_ports_supported_dialects,
   host_note_ports_rescan,
};

static bool CLAP_ABI host_audio_ports_is_rescan_flag_supported(const clap_host_t *host, uint32_t flag) {
   (void)host;
   (void)flag;
   return false;
}
static void CLAP_ABI host_audio_ports_rescan(const clap_host_t *host, uint32_t flags) {
   (void)host;
   (void)flags;
}
static const clap_host_audio_ports_t g_host_audio_ports = {
   host_audio_ports_is_rescan_flag_supported,
   host_audio_ports_rescan,
};

static bool CLAP_ABI host_thread_is_main(const clap_host_t *host) {
   (void)host;
   return !t_audio_thread;
}
static bool CLAP_ABI host_thread_is_audio(const clap_host_t *host) {
   (void)host;
   return t_audio_thread;
}
static const clap_host_thread_check_t g_host_thread_check = {
   host_thread_is_main,
   host_thread_is_audio,
};

static void CLAP_ABI host_gui_resize_hints_changed(const clap_host_t *host) {
   (void)host;
}
static bool CLAP_ABI host_gui_request_resize(const clap_host_t *host, uint32_t width, uint32_t height) {
   (void)host; (void)width; (void)height;
   return false;
}
static bool CLAP_ABI host_gui_request_show(const clap_host_t *host) {
   (void)host;
   atomic_store(&g_gui_show_requested, 1);
   return true;
}
static bool CLAP_ABI host_gui_request_hide(const clap_host_t *host) {
   (void)host;
   atomic_store(&g_gui_hide_requested, 1);
   return true;
}
static void CLAP_ABI host_gui_closed(const clap_host_t *host, bool was_destroyed) {
   (void)host;
   if (was_destroyed) {
      g_gui_created = false;
      g_gui_visible = false;
   } else {
      g_gui_visible = false;
   }
}
static const clap_host_gui_t g_host_gui = {
   host_gui_resize_hints_changed,
   host_gui_request_resize,
   host_gui_request_show,
   host_gui_request_hide,
   host_gui_closed,
};

static const void *CLAP_ABI host_get_extension(const clap_host_t *host, const char *id) {
   (void)host;
   if (!id) return NULL;
   if (strcmp(id, CLAP_EXT_PARAMS) == 0) return &g_host_params;
   if (strcmp(id, CLAP_EXT_STATE) == 0) return &g_host_state;
   if (strcmp(id, CLAP_EXT_LATENCY) == 0) return &g_host_latency;
   if (strcmp(id, CLAP_EXT_TAIL) == 0) return &g_host_tail;
   if (strcmp(id, CLAP_EXT_NOTE_PORTS) == 0) return &g_host_note_ports;
   if (strcmp(id, CLAP_EXT_AUDIO_PORTS) == 0) return &g_host_audio_ports;
   if (strcmp(id, CLAP_EXT_THREAD_CHECK) == 0) return &g_host_thread_check;
   if (strcmp(id, CLAP_EXT_GUI) == 0) return &g_host_gui;
   return NULL;
}

static void CLAP_ABI host_request_restart(const clap_host_t *host) {
   (void)host;
   atomic_store(&g_restart_requested, 1);
}
static void CLAP_ABI host_request_process(const clap_host_t *host) {
   (void)host;
}
static void CLAP_ABI host_request_callback(const clap_host_t *host) {
   (void)host;
   atomic_store(&g_callback_requested, 1);
}

static void init_host_struct(void) {
   memset(&g_host, 0, sizeof(g_host));
   g_host.clap_version = CLAP_VERSION;
   g_host.host_data = NULL;
   g_host.name = "CLAP Harness";
   g_host.vendor = "SoundMatch";
   g_host.url = "https://example.invalid/clap-harness";
   g_host.version = "1.0.0";
   g_host.get_extension = host_get_extension;
   g_host.request_restart = host_request_restart;
   g_host.request_process = host_request_process;
   g_host.request_callback = host_request_callback;
}

/* ------------------------------------------------------------------ */
/* event lists passed to plugin->process()                            */

typedef struct {
   const clap_event_header_t *ptrs[HX_MAX_EVENTS];
   uint32_t count;
} hx_evlist_t;

static uint32_t CLAP_ABI hx_ev_size(const clap_input_events_t *list) {
   return ((hx_evlist_t *)list->ctx)->count;
}
static const clap_event_header_t *CLAP_ABI hx_ev_get(const clap_input_events_t *list, uint32_t index) {
   hx_evlist_t *l = (hx_evlist_t *)list->ctx;
   return index < l->count ? l->ptrs[index] : NULL;
}
static bool CLAP_ABI hx_out_push(const clap_output_events_t *list, const clap_event_header_t *event) {
   (void)list;
   (void)event;
   return true;
}

/* ------------------------------------------------------------------ */
/* audio callback                                                     */

static void hx_render_block(float *out, uint32_t frames) {
   t_audio_thread = true;
   memset(out, 0, (size_t)frames * 2u * sizeof(float));
   if (!g_plugin || !g_active) {
      t_audio_thread = false;
      return;
   }

   pthread_mutex_lock(&g_plugin_lock);

   /* Optional test tone into audio inputs so effects have something to process. */
   if (g_in_port_count > 0u && g_in_buf) {
      if (g_tone_on) {
         for (uint32_t i = 0u; i < frames; i++) {
            g_in_buf[i] = 0.18f * sinf(6.28318531f * g_sine_phase);
            g_sine_phase += 220.0f / (float)g_sample_rate;
            if (g_sine_phase >= 1.0f) g_sine_phase -= 1.0f;
         }
      } else {
         memset(g_in_buf, 0, (size_t)frames * sizeof(float));
      }
   }

   /* Zero output scratch buffers. */
   for (uint32_t p = 0u; p < g_out_port_count; p++) {
      uint32_t ch = g_out_ch[p] < 2u ? g_out_ch[p] : 2u;
      for (uint32_t c = 0u; c < ch; c++) {
         if (g_out_buf[p][c]) memset(g_out_buf[p][c], 0, (size_t)frames * sizeof(float));
      }
   }

   if (atomic_exchange(&g_reset_requested, 0)) {
      if (g_plugin->reset) g_plugin->reset(g_plugin);
   }

   /* Convert queued UI events into CLAP events. */
   hx_pending_t pending[HX_MAX_EVENTS];
   uint32_t npend = 0u;
   pthread_mutex_lock(&g_q_lock);
   while (g_q_head != g_q_tail && npend < HX_MAX_EVENTS) {
      pending[npend++] = g_queue[g_q_head];
      g_q_head = (g_q_head + 1u) % HX_Q_CAP;
   }
   pthread_mutex_unlock(&g_q_lock);

   clap_event_note_t note_evs[HX_MAX_EVENTS];
   clap_event_param_value_t param_evs[HX_MAX_EVENTS];
   clap_event_midi_t midi_evs[HX_MAX_EVENTS];
   hx_evlist_t evlist;
   evlist.count = 0u;
   uint32_t n_notes = 0u, n_params = 0u, n_midis = 0u;
   for (uint32_t i = 0u; i < npend; i++) {
      hx_pending_t pe = pending[i];
      if (pe.type == CLAP_EVENT_NOTE_ON || pe.type == CLAP_EVENT_NOTE_OFF) {
         if (g_use_midi_notes) {
            clap_event_midi_t *m = &midi_evs[n_midis++];
            memset(m, 0, sizeof(*m));
            m->header.size = (uint32_t)sizeof(clap_event_midi_t);
            m->header.time = 0u;
            m->header.space_id = CLAP_CORE_EVENT_SPACE_ID;
            m->header.type = CLAP_EVENT_MIDI;
            m->port_index = 0u;
            m->data[0] = (uint8_t)(pe.type == CLAP_EVENT_NOTE_ON ? 0x90u : 0x80u);
            m->data[1] = (uint8_t)(pe.key & 0x7F);
            double vel = clamp_d(pe.double_value, 0.0, 1.0);
            m->data[2] = (uint8_t)(vel * 127.0 + 0.5);
            evlist.ptrs[evlist.count++] = &m->header;
         } else {
            clap_event_note_t *n = &note_evs[n_notes++];
            memset(n, 0, sizeof(*n));
            n->header.size = (uint32_t)sizeof(clap_event_note_t);
            n->header.time = 0u;
            n->header.space_id = CLAP_CORE_EVENT_SPACE_ID;
            n->header.type = pe.type;
            n->note_id = -1;
            n->port_index = 0;
            n->channel = 0;
            n->key = (int16_t)pe.key;
            n->velocity = clamp_d(pe.double_value, 0.0, 1.0);
            evlist.ptrs[evlist.count++] = &n->header;
         }
      } else if (pe.type == CLAP_EVENT_PARAM_VALUE) {
         clap_event_param_value_t *pv = &param_evs[n_params++];
         memset(pv, 0, sizeof(*pv));
         pv->header.size = (uint32_t)sizeof(clap_event_param_value_t);
         pv->header.time = 0u;
         pv->header.space_id = CLAP_CORE_EVENT_SPACE_ID;
         pv->header.type = CLAP_EVENT_PARAM_VALUE;
         pv->param_id = pe.param_id;
         pv->cookie = NULL;
         pv->note_id = -1;
         pv->port_index = -1;
         pv->channel = -1;
         pv->key = -1;
         pv->value = pe.double_value;
         evlist.ptrs[evlist.count++] = &pv->header;
      }
   }

   clap_input_events_t in_events = { &evlist, hx_ev_size, hx_ev_get };
   clap_output_events_t out_events = { NULL, hx_out_push };
   clap_audio_buffer_t in_bufs[HX_MAX_PORTS];
   clap_audio_buffer_t out_bufs[HX_MAX_PORTS];
   memset(in_bufs, 0, sizeof(in_bufs));
   memset(out_bufs, 0, sizeof(out_bufs));
   for (uint32_t p = 0u; p < g_in_port_count; p++) {
      in_bufs[p].data32 = g_in_ptrs[p];
      in_bufs[p].channel_count = g_in_ch[p];
   }
   for (uint32_t p = 0u; p < g_out_port_count; p++) {
      out_bufs[p].data32 = g_out_ptrs[p];
      out_bufs[p].channel_count = g_out_ch[p];
   }

   clap_process_t proc;
   memset(&proc, 0, sizeof(proc));
   proc.steady_time = g_sample_time;
   g_sample_time += (int64_t)frames;
   proc.frames_count = frames;
   proc.transport = NULL;
   proc.audio_inputs = g_in_port_count > 0u ? in_bufs : NULL;
   proc.audio_outputs = g_out_port_count > 0u ? out_bufs : NULL;
   proc.audio_inputs_count = g_in_port_count;
   proc.audio_outputs_count = g_out_port_count;
   proc.in_events = &in_events;
   proc.out_events = &out_events;

   clap_process_status status = g_plugin->process(g_plugin, &proc);
   if (status == CLAP_PROCESS_ERROR) {
      atomic_fetch_add(&g_process_errors, 1u);
   } else if (g_out_port_count > 0u && g_out_ch[0] > 0u) {
      const float *l = g_out_buf[0][0];
      const float *r = g_out_ch[0] > 1u && g_out_buf[0][1] ? g_out_buf[0][1] : l;
      float vol = atomic_load(&g_volume);
      float peak = 0.0f;
      for (uint32_t i = 0u; i < frames; i++) {
         float a = l ? l[i] : 0.0f;
         float b = r ? r[i] : a;
         if (!isfinite(a)) a = 0.0f;
         if (!isfinite(b)) b = 0.0f;
         a *= vol;
         b *= vol;
         out[2u * i] = a;
         out[2u * i + 1u] = b;
         float aa = fabsf(a);
         float bb = fabsf(b);
         if (aa > peak) peak = aa;
         if (bb > peak) peak = bb;
      }
      float old = atomic_load(&g_peak);
      if (peak > old) atomic_store(&g_peak, peak);
   }

   pthread_mutex_unlock(&g_plugin_lock);
   t_audio_thread = false;
}

#ifdef __APPLE__
static void audio_callback(void *user, AudioQueueRef aq, AudioQueueBufferRef buf) {
   (void)user;
   uint32_t frames = (uint32_t)(buf->mAudioDataBytesCapacity / (2u * sizeof(float)));
   if (frames > HX_BLOCK_FRAMES) frames = HX_BLOCK_FRAMES;
   float *out = (float *)buf->mAudioData;
   hx_render_block(out, frames);
   buf->mAudioDataByteSize = frames * 2u * (uint32_t)sizeof(float);
   AudioQueueEnqueueBuffer(aq, buf, 0u, NULL);
}
#else
static void *linux_audio_thread(void *arg) {
   (void)arg;
   float out[HX_BLOCK_FRAMES * 2u];
   while (!atomic_load(&g_audio_stop)) {
      hx_render_block(out, HX_BLOCK_FRAMES);
      snd_pcm_sframes_t wrote = snd_pcm_writei(g_pcm, out, HX_BLOCK_FRAMES);
      if (wrote < 0) {
         if (snd_pcm_recover(g_pcm, (int)wrote, 1) < 0) break;
      } else if (wrote == 0) {
         struct timespec ts = {0, 1000000L};
         nanosleep(&ts, NULL);
      }
   }
   return NULL;
}
#endif

/* ------------------------------------------------------------------ */
/* audio device control                                               */

static int audio_start_internal(void) {
   if (g_audio_running) return 0;
#ifdef __APPLE__
   AudioStreamBasicDescription fmt;
   memset(&fmt, 0, sizeof(fmt));
   fmt.mSampleRate = g_sample_rate > 0.0 ? g_sample_rate : HX_DEFAULT_SR;
   fmt.mFormatID = kAudioFormatLinearPCM;
   fmt.mFormatFlags = kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked;
   fmt.mChannelsPerFrame = 2u;
   fmt.mBitsPerChannel = 32u;
   fmt.mBytesPerFrame = 8u;
   fmt.mFramesPerPacket = 1u;
   fmt.mBytesPerPacket = 8u;
   OSStatus st = AudioQueueNewOutput(&fmt, audio_callback, NULL, NULL, NULL, 0u, &g_aq);
   if (st != noErr || !g_aq) {
      g_aq = NULL;
      return -1;
   }
   UInt32 bytes = HX_BLOCK_FRAMES * 2u * (UInt32)sizeof(float);
   for (uint32_t i = 0u; i < HX_AQ_BUFFERS; i++) {
      st = AudioQueueAllocateBuffer(g_aq, bytes, &g_aq_buffers[i]);
      if (st != noErr) break;
      memset(g_aq_buffers[i]->mAudioData, 0, bytes);
      g_aq_buffers[i]->mAudioDataByteSize = bytes;
      AudioQueueEnqueueBuffer(g_aq, g_aq_buffers[i], 0u, NULL);
   }
   if (st != noErr) {
      AudioQueueDispose(g_aq, true);
      g_aq = NULL;
      return -1;
   }
   st = AudioQueueStart(g_aq, NULL);
   if (st != noErr) {
      AudioQueueDispose(g_aq, true);
      g_aq = NULL;
      return -1;
   }
   g_audio_running = true;
   return 0;
#else
   unsigned rate = (unsigned)(g_sample_rate > 0.0 ? g_sample_rate : HX_DEFAULT_SR);
   int err = snd_pcm_open(&g_pcm, "default", SND_PCM_STREAM_PLAYBACK, 0);
   if (err < 0 || !g_pcm) {
      g_pcm = NULL;
      return -1;
   }
   err = snd_pcm_set_params(g_pcm, SND_PCM_FORMAT_FLOAT_LE, SND_PCM_ACCESS_RW_INTERLEAVED,
                            2u, rate, 1, 50000u);
   if (err < 0) {
      snd_pcm_close(g_pcm);
      g_pcm = NULL;
      return -1;
   }
   atomic_store(&g_audio_stop, 0);
   if (pthread_create(&g_audio_tid, NULL, linux_audio_thread, NULL) != 0) {
      snd_pcm_close(g_pcm);
      g_pcm = NULL;
      return -1;
   }
   g_audio_thread_started = true;
   g_audio_running = true;
   return 0;
#endif
}

static void audio_stop_internal(void) {
#ifdef __APPLE__
   if (!g_aq) {
      g_audio_running = false;
      return;
   }
   AudioQueueStop(g_aq, true);
   AudioQueueDispose(g_aq, true);
   g_aq = NULL;
   g_audio_running = false;
#else
   atomic_store(&g_audio_stop, 1);
   if (g_audio_thread_started) {
      pthread_join(g_audio_tid, NULL);
      g_audio_thread_started = false;
   }
   if (g_pcm) {
      snd_pcm_drop(g_pcm);
      snd_pcm_close(g_pcm);
      g_pcm = NULL;
   }
   g_audio_running = false;
#endif
}

/* ------------------------------------------------------------------ */
/* plugin / library lifecycle                                         */

static void free_audio_buffers(void) {
   for (uint32_t p = 0u; p < HX_MAX_PORTS; p++) {
      for (uint32_t c = 0u; c < 2u; c++) {
         free(g_out_buf[p][c]);
         g_out_buf[p][c] = NULL;
      }
      free(g_out_ptrs[p]);
      g_out_ptrs[p] = NULL;
      free(g_in_ptrs[p]);
      g_in_ptrs[p] = NULL;
   }
   free(g_out_extra_buf);
   g_out_extra_buf = NULL;
   free(g_in_buf);
   g_in_buf = NULL;
}

static void close_instance(void) {
   audio_stop_internal();
   pthread_mutex_lock(&g_plugin_lock);
   if (g_plugin) {
      if (g_processing && g_plugin->stop_processing) g_plugin->stop_processing(g_plugin);
      g_processing = false;
      if (g_active) g_plugin->deactivate(g_plugin);
      g_active = false;
      if (g_gui_created && g_gui_ext && g_gui_ext->destroy) g_gui_ext->destroy(g_plugin);
      g_gui_created = false;
      g_gui_visible = false;
      g_gui_ext = NULL;
      g_plugin->destroy(g_plugin);
      g_plugin = NULL;
   }
   pthread_mutex_unlock(&g_plugin_lock);
   free_audio_buffers();
   g_audio_ports_ext = NULL;
   g_note_ports_ext = NULL;
   g_params_ext = NULL;
   g_state_ext = NULL;
   g_latency_ext = NULL;
   g_tail_ext = NULL;
   g_gui_ext = NULL;
   g_gui_created = false;
   g_gui_visible = false;
   atomic_store(&g_gui_show_requested, 0);
   atomic_store(&g_gui_hide_requested, 0);
   g_in_port_count = 0u;
   g_out_port_count = 0u;
   g_param_count = 0u;
   g_note_input = false;
   g_use_midi_notes = false;
   g_sample_time = 0;
   memset(g_params, 0, sizeof(g_params));
   memset(g_in_ch, 0, sizeof(g_in_ch));
   memset(g_out_ch, 0, sizeof(g_out_ch));
   q_clear();
   atomic_store(&g_process_errors, 0u);
   atomic_store(&g_peak, 0.0f);
   atomic_store(&g_reset_requested, 0);
   atomic_store(&g_restart_requested, 0);
   atomic_store(&g_callback_requested, 0);
   atomic_store(&g_params_dirty, 0);
}

/* Resolve a bundle path (`Foo.clap` dir or executable file) to its Mach-O executable. */
static int resolve_macho(const char *bundle, char *out, size_t cap) {
   struct stat st;
   if (stat(bundle, &st) != 0) return -1;
   if (!S_ISDIR(st.st_mode)) {
      snprintf(out, cap, "%s", bundle);
      return 0;
   }
   const char *base = strrchr(bundle, '/');
   base = base ? base + 1 : bundle;
   size_t base_len = strlen(base);
   size_t stem_len = base_len;
   if (base_len > 5u && strcmp(base + base_len - 5u, ".clap") == 0) stem_len = base_len - 5u;
   char stem[256];
   if (stem_len >= sizeof(stem)) stem_len = sizeof(stem) - 1u;
   memcpy(stem, base, stem_len);
   stem[stem_len] = 0;
   snprintf(out, cap, "%s/Contents/MacOS/%s", bundle, stem);
   if (stat(out, &st) == 0 && S_ISREG(st.st_mode)) return 0;
   char dir[1800];
   snprintf(dir, sizeof(dir), "%s/Contents/MacOS", bundle);
   DIR *d = opendir(dir);
   if (!d) return -1;
   struct dirent *de;
   int rc = -1;
   while ((de = readdir(d)) != NULL) {
      if (de->d_name[0] == '.') continue;
      char cand[2048];
      snprintf(cand, sizeof(cand), "%s/%s", dir, de->d_name);
      if (stat(cand, &st) == 0 && S_ISREG(st.st_mode)) {
         snprintf(out, cap, "%s", cand);
         rc = 0;
         break;
      }
   }
   closedir(d);
   return rc;
}

/* ------------------------------------------------------------------ */
/* exported C ABI for Blood                                           */

int hx_load(const uint8_t *path, size_t path_len, uint8_t *err, size_t err_cap) {
   hx_close();
   if (!path || path_len == 0u || path_len >= sizeof(g_bundle_path)) {
      hx_err(err, err_cap, "invalid plugin path");
      return -1;
   }
   memcpy(g_bundle_path, path, path_len);
   g_bundle_path[path_len] = 0;
   if (resolve_macho(g_bundle_path, g_macho_path, sizeof(g_macho_path)) != 0) {
      hx_err(err, err_cap, "no CLAP executable found in bundle");
      return -2;
   }
   g_dl = dlopen(g_macho_path, RTLD_NOW | RTLD_LOCAL);
   if (!g_dl) {
      hx_err(err, err_cap, "%s", dlerror() ? dlerror() : "dlopen failed");
      return -3;
   }
   g_entry = (const clap_plugin_entry_t *)dlsym(g_dl, "clap_entry");
   if (!g_entry) {
      hx_err(err, err_cap, "bundle does not export clap_entry");
      hx_close();
      return -4;
   }
   if (g_entry->clap_version.major != 1u || !g_entry->init || !g_entry->get_factory) {
      hx_err(err, err_cap, "unsupported CLAP version %u.%u.%u", g_entry->clap_version.major,
             g_entry->clap_version.minor, g_entry->clap_version.revision);
      hx_close();
      return -5;
   }
   if (!g_entry->init(g_bundle_path)) {
      hx_err(err, err_cap, "clap_entry.init() returned false");
      hx_close();
      return -6;
   }
   g_entry_inited = true;
   g_factory = (const clap_plugin_factory_t *)g_entry->get_factory(CLAP_PLUGIN_FACTORY_ID);
   if (!g_factory || !g_factory->get_plugin_count || !g_factory->get_plugin_descriptor || !g_factory->create_plugin) {
      hx_err(err, err_cap, "plugin factory not available");
      hx_close();
      return -7;
   }
   g_plugin_count = g_factory->get_plugin_count(g_factory);
   if (g_plugin_count == 0u) {
      hx_err(err, err_cap, "factory reports zero plugins");
      hx_close();
      return -8;
   }
   return (int)g_plugin_count;
}

static const clap_plugin_descriptor_t *desc_at(int index) {
   if (!g_factory || index < 0 || (uint32_t)index >= g_plugin_count) return NULL;
   return g_factory->get_plugin_descriptor(g_factory, (uint32_t)index);
}

int hx_plugin_name(int index, uint8_t *out, size_t cap) {
   const clap_plugin_descriptor_t *d = desc_at(index);
   return hx_copy(d ? d->name : "", out, cap);
}
int hx_plugin_id(int index, uint8_t *out, size_t cap) {
   const clap_plugin_descriptor_t *d = desc_at(index);
   return hx_copy(d ? d->id : "", out, cap);
}
int hx_plugin_vendor(int index, uint8_t *out, size_t cap) {
   const clap_plugin_descriptor_t *d = desc_at(index);
   return hx_copy(d ? d->vendor : "", out, cap);
}
int hx_plugin_version(int index, uint8_t *out, size_t cap) {
   const clap_plugin_descriptor_t *d = desc_at(index);
   return hx_copy(d ? d->version : "", out, cap);
}
int hx_plugin_description(int index, uint8_t *out, size_t cap) {
   const clap_plugin_descriptor_t *d = desc_at(index);
   return hx_copy(d ? d->description : "", out, cap);
}

int hx_open(int index, double sample_rate, uint8_t *err, size_t err_cap) {
   if (!g_factory) {
      hx_err(err, err_cap, "no plugin library loaded");
      return -1;
   }
   close_instance();
   const clap_plugin_descriptor_t *desc = desc_at(index);
   if (!desc || !desc->id) {
      hx_err(err, err_cap, "invalid plugin index %d", index);
      return -2;
   }
   if (sample_rate < 8000.0 || sample_rate > 192000.0) sample_rate = HX_DEFAULT_SR;
   g_sample_rate = sample_rate;
   init_host_struct();

   const clap_plugin_t *plugin = g_factory->create_plugin(g_factory, &g_host, desc->id);
   if (!plugin) {
      hx_err(err, err_cap, "create_plugin() failed");
      return -3;
   }
   g_plugin = plugin;
   if (!plugin->init || !plugin->init(plugin)) {
      hx_err(err, err_cap, "plugin->init() failed");
      close_instance();
      return -4;
   }
   g_audio_ports_ext = (const clap_plugin_audio_ports_t *)plugin->get_extension(plugin, CLAP_EXT_AUDIO_PORTS);
   g_note_ports_ext = (const clap_plugin_note_ports_t *)plugin->get_extension(plugin, CLAP_EXT_NOTE_PORTS);
   g_params_ext = (const clap_plugin_params_t *)plugin->get_extension(plugin, CLAP_EXT_PARAMS);
   g_state_ext = (const clap_plugin_state_t *)plugin->get_extension(plugin, CLAP_EXT_STATE);
   g_latency_ext = (const clap_plugin_latency_t *)plugin->get_extension(plugin, CLAP_EXT_LATENCY);
   g_tail_ext = (const clap_plugin_tail_t *)plugin->get_extension(plugin, CLAP_EXT_TAIL);
   g_gui_ext = (const clap_plugin_gui_t *)plugin->get_extension(plugin, CLAP_EXT_GUI);
   g_gui_created = false;
   g_gui_visible = false;

   if (g_audio_ports_ext) {
      uint32_t ni = g_audio_ports_ext->count(plugin, true);
      uint32_t no = g_audio_ports_ext->count(plugin, false);
      if (ni > HX_MAX_PORTS || no > HX_MAX_PORTS) {
         hx_err(err, err_cap, "too many audio ports (%u in, %u out)", ni, no);
         close_instance();
         return -5;
      }
      g_in_port_count = ni;
      g_out_port_count = no;
      for (uint32_t p = 0u; p < ni; p++) {
         clap_audio_port_info_t info;
         memset(&info, 0, sizeof(info));
         g_in_ch[p] = g_audio_ports_ext->get(plugin, p, true, &info) && info.channel_count > 0u ? info.channel_count : 1u;
      }
      for (uint32_t p = 0u; p < no; p++) {
         clap_audio_port_info_t info;
         memset(&info, 0, sizeof(info));
         g_out_ch[p] = g_audio_ports_ext->get(plugin, p, false, &info) && info.channel_count > 0u ? info.channel_count : 1u;
      }
   }

   if (g_note_ports_ext && g_note_ports_ext->count(plugin, true) > 0u) {
      g_note_input = true;
      clap_note_port_info_t ni;
      memset(&ni, 0, sizeof(ni));
      if (g_note_ports_ext->get(plugin, 0u, true, &ni)) {
         uint32_t d = ni.supported_dialects;
         if (d != 0u && (d & CLAP_NOTE_DIALECT_CLAP) == 0u && (d & CLAP_NOTE_DIALECT_MIDI) != 0u) {
            g_use_midi_notes = true;
         }
      }
   }

   if (g_params_ext) {
      uint32_t count = g_params_ext->count(plugin);
      if (count > HX_MAX_PARAMS) {
         hx_err(err, err_cap, "plugin declares %u parameters (limit %u)", count, (uint32_t)HX_MAX_PARAMS);
         close_instance();
         return -6;
      }
      g_param_count = count;
      for (uint32_t i = 0u; i < count; i++) {
         clap_param_info_t info;
         memset(&info, 0, sizeof(info));
         if (!g_params_ext->get_info(plugin, i, &info)) {
            memset(&g_params[i], 0, sizeof(g_params[i]));
            snprintf(g_params[i].name, sizeof(g_params[i].name), "Parameter %u", i);
            g_params[i].min_value = 0.0;
            g_params[i].max_value = 1.0;
            g_params[i].default_value = 0.0;
            g_params[i].value = 0.0;
            continue;
         }
         hx_param_t *p = &g_params[i];
         memset(p, 0, sizeof(*p));
         p->id = info.id;
         p->flags = info.flags;
         p->min_value = info.min_value;
         p->max_value = info.max_value;
         p->default_value = info.default_value;
         p->value = info.default_value;
         snprintf(p->name, sizeof(p->name), "%s", info.name);
         snprintf(p->module, sizeof(p->module), "%s", info.module);
         double cur = info.default_value;
         if (g_params_ext->get_value && g_params_ext->get_value(plugin, info.id, &cur)) p->value = cur;
      }
   }

   /* Allocate audio scratch buffers for the declared ports. */
   if (g_out_port_count > 0u) g_out_extra_buf = (float *)calloc(HX_BLOCK_FRAMES, sizeof(float));
   if (g_in_port_count > 0u) g_in_buf = (float *)calloc(HX_BLOCK_FRAMES, sizeof(float));
   for (uint32_t p = 0u; p < g_out_port_count; p++) {
      uint32_t ch = g_out_ch[p];
      g_out_ptrs[p] = (float **)calloc(ch > 0u ? ch : 1u, sizeof(float *));
      if (!g_out_ptrs[p]) {
         hx_err(err, err_cap, "out of memory for audio buffers");
         close_instance();
         return -7;
      }
      for (uint32_t c = 0u; c < ch; c++) {
         if (c < 2u) {
            g_out_buf[p][c] = (float *)calloc(HX_BLOCK_FRAMES, sizeof(float));
            g_out_ptrs[p][c] = g_out_buf[p][c];
         } else {
            g_out_ptrs[p][c] = g_out_extra_buf;
         }
      }
   }
   for (uint32_t p = 0u; p < g_in_port_count; p++) {
      uint32_t ch = g_in_ch[p];
      g_in_ptrs[p] = (float **)calloc(ch > 0u ? ch : 1u, sizeof(float *));
      if (!g_in_ptrs[p]) {
         hx_err(err, err_cap, "out of memory for input buffers");
         close_instance();
         return -7;
      }
      for (uint32_t c = 0u; c < ch; c++) g_in_ptrs[p][c] = g_in_buf;
   }

   if (!plugin->activate || !plugin->activate(plugin, g_sample_rate, 64u, HX_BLOCK_FRAMES)) {
      hx_err(err, err_cap, "plugin->activate() failed");
      close_instance();
      return -8;
   }
   g_active = true;
   if (!plugin->start_processing || !plugin->start_processing(plugin)) {
      hx_err(err, err_cap, "plugin->start_processing() failed");
      close_instance();
      return -9;
   }
   g_processing = true;
   atomic_store(&g_volume, 0.8f);
   g_tone_on = 1;
   g_sine_phase = 0.0f;
   if (audio_start_internal() != 0) {
      hx_err(err, err_cap, "audio device could not be started (plugin loaded; press Start Audio to retry)");
      return 1; /* plugin is open, audio unavailable */
   }
   return 0;
}

void hx_close(void) {
   close_instance();
   if (g_entry && g_entry_inited && g_entry->deinit) g_entry->deinit();
   g_entry_inited = false;
   if (g_dl) dlclose(g_dl);
   g_dl = NULL;
   g_entry = NULL;
   g_factory = NULL;
   g_plugin_count = 0u;
   g_bundle_path[0] = 0;
   g_macho_path[0] = 0;
}

int hx_is_open(void) { return g_plugin ? 1 : 0; }
int hx_audio_running(void) { return g_audio_running ? 1 : 0; }
int hx_audio_start(void) { return audio_start_internal() == 0 ? 0 : -1; }
void hx_audio_stop(void) { audio_stop_internal(); }

int hx_gui_supported(void) {
#ifdef __APPLE__
   if (!g_plugin || !g_gui_ext || !g_gui_ext->is_api_supported) return 0;
   bool flt = g_gui_ext->is_api_supported(g_plugin, CLAP_WINDOW_API_COCOA, true);
   bool emb = g_gui_ext->is_api_supported(g_plugin, CLAP_WINDOW_API_COCOA, false);
   return (flt || emb) ? 1 : 0;
#else
   /* The embedded host GUI window is Cocoa-only; on Linux use the plugin inside a DAW. */
   return 0;
#endif
}
int hx_gui_shown(void) { return g_gui_visible ? 1 : 0; }
int hx_gui_toggle(void) {
#ifdef __APPLE__
   if (!g_plugin || !g_gui_ext) return -1;
   if (!g_gui_created) {
      bool use_floating = g_gui_ext->is_api_supported && g_gui_ext->is_api_supported(g_plugin, CLAP_WINDOW_API_COCOA, true);
      if (!use_floating) return -2; /* embedded-only GUI needs a host window; use Bitwig for that */
      if (!g_gui_ext->create || !g_gui_ext->create(g_plugin, CLAP_WINDOW_API_COCOA, true)) return -3;
      g_gui_created = true;
      g_gui_visible = false;
      if (g_gui_ext->suggest_title && g_plugin->desc && g_plugin->desc->name) {
         g_gui_ext->suggest_title(g_plugin, g_plugin->desc->name);
      }
   }
   if (g_gui_visible) {
      if (g_gui_ext->hide) g_gui_ext->hide(g_plugin);
      g_gui_visible = false;
      return 0;
   }
   if (g_gui_ext->show && g_gui_ext->show(g_plugin)) {
      g_gui_visible = true;
      return 1;
   }
   return -4;
#else
   return -1;
#endif
}

void hx_set_volume(double gain) {
   double g = clamp_d(gain, 0.0, 2.0);
   atomic_store(&g_volume, (float)g);
}

float hx_level(void) { return atomic_exchange(&g_peak, 0.0f); }
unsigned hx_process_errors(void) { return atomic_load(&g_process_errors); }
int hx_take_params_dirty(void) { return atomic_exchange(&g_params_dirty, 0); }
int hx_audio_input_count(void) { return (int)g_in_port_count; }
int hx_audio_output_count(void) { return (int)g_out_port_count; }
int hx_output_channels(void) { return g_out_port_count > 0u ? (int)g_out_ch[0] : 0; }
int hx_has_note_input(void) { return g_note_input ? 1 : 0; }
int hx_note_uses_midi(void) { return g_use_midi_notes ? 1 : 0; }
int hx_param_count(void) { return (int)g_param_count; }
int hx_has_state(void) { return g_state_ext ? 1 : 0; }
int hx_latency_samples(void) {
   if (!g_plugin || !g_latency_ext || !g_latency_ext->get) return 0;
   return (int)g_latency_ext->get(g_plugin);
}
int hx_tail_samples(void) {
   if (!g_plugin || !g_tail_ext || !g_tail_ext->get) return 0;
   return (int)g_tail_ext->get(g_plugin);
}

int hx_param_name(int i, uint8_t *out, size_t cap) {
   if (i < 0 || (uint32_t)i >= g_param_count) return 0;
   return hx_copy(g_params[i].name, out, cap);
}
int hx_param_module(int i, uint8_t *out, size_t cap) {
   if (i < 0 || (uint32_t)i >= g_param_count) return 0;
   return hx_copy(g_params[i].module, out, cap);
}
double hx_param_min(int i) {
   if (i < 0 || (uint32_t)i >= g_param_count) return 0.0;
   return g_params[i].min_value;
}
double hx_param_max(int i) {
   if (i < 0 || (uint32_t)i >= g_param_count) return 1.0;
   return g_params[i].max_value;
}
double hx_param_default(int i) {
   if (i < 0 || (uint32_t)i >= g_param_count) return 0.0;
   return g_params[i].default_value;
}
unsigned hx_param_flags(int i) {
   if (i < 0 || (uint32_t)i >= g_param_count) return 0u;
   return g_params[i].flags;
}
double hx_param_value(int i) {
   if (i < 0 || (uint32_t)i >= g_param_count) return 0.0;
   return g_params[i].value;
}

int hx_param_text(int i, double value, uint8_t *out, size_t cap) {
   if (i < 0 || (uint32_t)i >= g_param_count) return 0;
   char tmp[512];
   tmp[0] = 0;
   bool ok = false;
   if (g_params_ext && g_params_ext->value_to_text) {
      pthread_mutex_lock(&g_plugin_lock);
      if (g_plugin) ok = g_params_ext->value_to_text(g_plugin, g_params[i].id, value, tmp, (uint32_t)sizeof(tmp));
      pthread_mutex_unlock(&g_plugin_lock);
   }
   if (!ok || tmp[0] == 0) snprintf(tmp, sizeof(tmp), "%.3f", value);
   return hx_copy(tmp, out, cap);
}

void hx_set_param(int i, double value) {
   if (i < 0 || (uint32_t)i >= g_param_count) return;
   hx_param_t *p = &g_params[i];
   double lo = p->min_value, hi = p->max_value;
   if (hi < lo) {
      double t = lo;
      lo = hi;
      hi = t;
   }
   p->value = clamp_d(value, lo, hi);
   hx_pending_t ev;
   ev.type = CLAP_EVENT_PARAM_VALUE;
   ev.key = 0;
   ev.double_value = p->value;
   ev.param_id = p->id;
   q_push(ev);
}

void hx_note_on(int key, double velocity) {
   if (key < 0 || key > 127) return;
   hx_pending_t ev;
   ev.type = CLAP_EVENT_NOTE_ON;
   ev.key = key;
   ev.double_value = clamp_d(velocity, 0.0, 1.0);
   ev.param_id = 0u;
   q_push(ev);
}
void hx_note_off(int key) {
   if (key < 0 || key > 127) return;
   hx_pending_t ev;
   ev.type = CLAP_EVENT_NOTE_OFF;
   ev.key = key;
   ev.double_value = 0.0;
   ev.param_id = 0u;
   q_push(ev);
}
void hx_all_notes_off(void) {
   for (int k = 0; k < 128; k++) hx_note_off(k);
}

void hx_reset_plugin(void) {
   if (!g_plugin) return;
   if (g_audio_running) {
      atomic_store(&g_reset_requested, 1);
   } else {
      pthread_mutex_lock(&g_plugin_lock);
      if (g_plugin && g_plugin->reset) g_plugin->reset(g_plugin);
      pthread_mutex_unlock(&g_plugin_lock);
   }
}

void hx_set_input_tone(int on) {
   g_tone_on = on ? 1 : 0;
}

void hx_poll(void) {
   if (atomic_exchange(&g_gui_show_requested, 0)) {
      if (g_plugin && g_gui_ext && g_gui_created && g_gui_ext->show && !g_gui_visible) {
         if (g_gui_ext->show(g_plugin)) g_gui_visible = true;
      }
   }
   if (atomic_exchange(&g_gui_hide_requested, 0)) {
      if (g_plugin && g_gui_ext && g_gui_created && g_gui_ext->hide && g_gui_visible) {
         g_gui_ext->hide(g_plugin);
         g_gui_visible = false;
      }
   }
   if (atomic_exchange(&g_callback_requested, 0)) {
      pthread_mutex_lock(&g_plugin_lock);
      if (g_plugin && g_plugin->on_main_thread) g_plugin->on_main_thread(g_plugin);
      pthread_mutex_unlock(&g_plugin_lock);
   }
   if (atomic_exchange(&g_restart_requested, 0)) {
      bool was_running = g_audio_running;
      audio_stop_internal();
      pthread_mutex_lock(&g_plugin_lock);
      if (g_plugin && g_active) {
         if (g_processing && g_plugin->stop_processing) g_plugin->stop_processing(g_plugin);
         g_processing = false;
         g_plugin->deactivate(g_plugin);
         g_active = false;
         if (g_plugin->activate && g_plugin->activate(g_plugin, g_sample_rate, 64u, HX_BLOCK_FRAMES)) {
            g_active = true;
            if (g_plugin->start_processing && g_plugin->start_processing(g_plugin)) g_processing = true;
         }
      }
      pthread_mutex_unlock(&g_plugin_lock);
      if (was_running) (void)audio_start_internal();
   }
}

typedef struct {
   FILE *f;
} hx_file_stream_t;

static int64_t CLAP_ABI hx_stream_write(const clap_ostream_t *s, const void *buf, uint64_t size) {
   hx_file_stream_t *st = (hx_file_stream_t *)s->ctx;
   size_t n = fwrite(buf, 1u, (size_t)size, st->f);
   return n == 0u && size > 0u ? -1 : (int64_t)n;
}
static int64_t CLAP_ABI hx_stream_read(const clap_istream_t *s, void *buf, uint64_t size) {
   hx_file_stream_t *st = (hx_file_stream_t *)s->ctx;
   size_t n = fread(buf, 1u, (size_t)size, st->f);
   return (int64_t)n;
}

int hx_save_state(const uint8_t *path, size_t path_len, uint8_t *err, size_t err_cap) {
   if (!g_plugin || !g_state_ext || !g_state_ext->save) {
      hx_err(err, err_cap, "plugin does not implement clap.state");
      return -1;
   }
   char p[2048];
   if (!path || path_len == 0u || path_len >= sizeof(p)) {
      hx_err(err, err_cap, "invalid state path");
      return -2;
   }
   memcpy(p, path, path_len);
   p[path_len] = 0;
   FILE *f = fopen(p, "wb");
   if (!f) {
      hx_err(err, err_cap, "could not create state file");
      return -3;
   }
   hx_file_stream_t st = { f };
   clap_ostream_t os = { &st, hx_stream_write };
   pthread_mutex_lock(&g_plugin_lock);
   bool ok = g_state_ext->save(g_plugin, &os);
   pthread_mutex_unlock(&g_plugin_lock);
   fclose(f);
   if (!ok) {
      hx_err(err, err_cap, "state save failed");
      return -4;
   }
   return 0;
}

int hx_load_state(const uint8_t *path, size_t path_len, uint8_t *err, size_t err_cap) {
   if (!g_plugin || !g_state_ext || !g_state_ext->load) {
      hx_err(err, err_cap, "plugin does not implement clap.state");
      return -1;
   }
   char p[2048];
   if (!path || path_len == 0u || path_len >= sizeof(p)) {
      hx_err(err, err_cap, "invalid state path");
      return -2;
   }
   memcpy(p, path, path_len);
   p[path_len] = 0;
   FILE *f = fopen(p, "rb");
   if (!f) {
      hx_err(err, err_cap, "could not open state file");
      return -3;
   }
   hx_file_stream_t st = { f };
   clap_istream_t is = { &st, hx_stream_read };
   pthread_mutex_lock(&g_plugin_lock);
   bool ok = g_state_ext->load(g_plugin, &is);
   if (ok && g_params_ext && g_params_ext->get_value) {
      for (uint32_t i = 0u; i < g_param_count; i++) {
         double cur = g_params[i].value;
         if (g_params_ext->get_value(g_plugin, g_params[i].id, &cur)) g_params[i].value = cur;
      }
   }
   pthread_mutex_unlock(&g_plugin_lock);
   fclose(f);
   if (!ok) {
      hx_err(err, err_cap, "state load failed");
      return -4;
   }
   return 0;
}
