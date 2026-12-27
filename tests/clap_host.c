/*
 * Minimal standalone CLAP host for SoundMatch plugins (no DAW required).
 *
 *   cc -std=c11 -Ivendor/clap/include tests/clap_host.c -o /tmp/clap_host
 *   /tmp/clap_host path/to/SoundMatch-foo.clap/Contents/MacOS/SoundMatch-foo
 *
 * Exercises the entry point, factory/descriptor, audio/note/param extensions, sample-accurate
 * note-on and MIDI note-on rendering, note-off release to silence, parameter flush, and the
 * state save/load round trip. Exits non-zero on failure.
 */
#include <dlfcn.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <clap/clap.h>

static int failures = 0;

static void check(bool ok, const char *what) {
   if (!ok) {
      fprintf(stderr, "FAIL: %s\n", what);
      failures++;
   } else {
      printf("ok: %s\n", what);
   }
}

static const void *host_get_ext(const clap_host_t *h, const char *id) { (void)h; (void)id; return NULL; }
static void host_restart(const clap_host_t *h) { (void)h; }
static void host_process(const clap_host_t *h) { (void)h; }
static void host_callback(const clap_host_t *h) { (void)h; }

typedef struct {
   const clap_input_events_t *api;
   clap_event_header_t **evs;
   uint32_t n;
} evlist;
static uint32_t ev_size(const clap_input_events_t *l) { return ((evlist *)l->ctx)->n; }
static const clap_event_header_t *ev_get(const clap_input_events_t *l, uint32_t i) { return ((evlist *)l->ctx)->evs[i]; }

static clap_event_header_t *mk_event(uint16_t type, uint32_t time, size_t size, uint16_t space_id) {
   clap_event_header_t *e = calloc(1, size);
   e->size = (uint32_t)size;
   e->time = time;
   e->space_id = space_id;
   e->type = type;
   return e;
}

static clap_event_note_t *mk_note(uint16_t type, uint32_t time, int16_t key, double vel) {
   clap_event_note_t *e = (clap_event_note_t *)mk_event(type, time, sizeof(clap_event_note_t), 0);
   e->note_id = -1;
   e->port_index = 0;
   e->channel = 0;
   e->key = key;
   e->velocity = vel;
   return e;
}

static clap_event_param_value_t *mk_param(clap_id id, uint32_t time, double value) {
   clap_event_param_value_t *e = (clap_event_param_value_t *)mk_event(CLAP_EVENT_PARAM_VALUE, time, sizeof(clap_event_param_value_t), 0);
   e->param_id = id;
   e->note_id = -1;
   e->port_index = -1;
   e->channel = -1;
   e->key = -1;
   e->value = value;
   return e;
}

typedef struct {
   unsigned char data[4096];
   size_t len;
   size_t pos;
   bool fail_after_first;
} membuf;

static int64_t mem_write(const clap_ostream_t *s, const void *buf, uint64_t n) {
   membuf *m = (membuf *)s->ctx;
   if (m->fail_after_first) return -1;
   if (m->len + n > sizeof(m->data)) return -1;
   memcpy(m->data + m->len, buf, (size_t)n);
   m->len += (size_t)n;
   return (int64_t)n;
}

static int64_t mem_read(const clap_istream_t *s, void *buf, uint64_t n) {
   membuf *m = (membuf *)s->ctx;
   if (m->fail_after_first) return -1;
   size_t left = m->len - m->pos;
   size_t take = n < left ? (size_t)n : left;
   if (take == 0u) return 0;
   memcpy(buf, m->data + m->pos, take);
   m->pos += take;
   return (int64_t)take;
}

int main(int argc, char **argv) {
   if (argc < 2) {
      fprintf(stderr, "usage: %s <path-to-plugin-macho>\n", argv[0]);
      return 2;
   }
   const char *path = argv[1];
   void *lib = dlopen(path, RTLD_NOW);
   if (!lib) { fprintf(stderr, "dlopen failed: %s\n", dlerror()); return 2; }
   const clap_plugin_entry_t *entry = (const clap_plugin_entry_t *)dlsym(lib, "clap_entry");
   if (!entry) { fprintf(stderr, "no clap_entry symbol: %s\n", dlerror()); return 2; }
   check(entry->clap_version.major == 1u, "clap_entry version major is 1");
   check(entry->init(path), "entry init");
   const clap_plugin_factory_t *factory = (const clap_plugin_factory_t *)entry->get_factory(CLAP_PLUGIN_FACTORY_ID);
   check(factory != NULL, "plugin factory present");
   if (!factory) return 1;
   check(factory->get_plugin_count(factory) >= 1u, "at least one plugin");
   const clap_plugin_descriptor_t *desc = factory->get_plugin_descriptor(factory, 0);
   check(desc != NULL && desc->id && desc->name && desc->vendor && desc->version, "descriptor fields populated");
   printf("plugin: %s (%s) by %s\n", desc->name, desc->id, desc->vendor);

   clap_host_t host;
   memset(&host, 0, sizeof(host));
   host.clap_version = CLAP_VERSION;
   host.name = "SoundMatch Harness";
   host.vendor = "Test";
   host.url = "https://example.invalid";
   host.version = "1.0";
   host.get_extension = host_get_ext;
   host.request_restart = host_restart;
   host.request_process = host_process;
   host.request_callback = host_callback;

   const clap_plugin_t *plugin = factory->create_plugin(factory, &host, desc->id);
   check(plugin != NULL, "create_plugin");
   if (!plugin) return 1;
   check(plugin->init(plugin), "plugin init");
   check(plugin->activate(plugin, 48000.0, 32u, 4096u), "activate at 48 kHz");
   check(plugin->start_processing(plugin), "start_processing");

   const clap_plugin_audio_ports_t *ap = (const clap_plugin_audio_ports_t *)plugin->get_extension(plugin, CLAP_EXT_AUDIO_PORTS);
   check(ap != NULL, "audio-ports extension");
   clap_audio_port_info_t port_info;
   if (ap) {
      check(ap->count(plugin, true) == 0u && ap->count(plugin, false) == 1u, "one stereo output, no audio input");
      check(ap->get(plugin, 0u, false, &port_info) && port_info.channel_count == 2u, "output port is stereo");
   }
   const clap_plugin_note_ports_t *np = (const clap_plugin_note_ports_t *)plugin->get_extension(plugin, CLAP_EXT_NOTE_PORTS);
   check(np != NULL && np->count(plugin, true) == 1u, "one note input port");
   const clap_plugin_params_t *params = (const clap_plugin_params_t *)plugin->get_extension(plugin, CLAP_EXT_PARAMS);
   check(params != NULL, "params extension");
   const clap_plugin_state_t *state = (const clap_plugin_state_t *)plugin->get_extension(plugin, CLAP_EXT_STATE);
   check(state != NULL, "state extension");
   uint32_t param_count = params ? params->count(plugin) : 0u;
   check(param_count >= 24u, "learned parameters exposed");
   if (!params || param_count == 0u) return 1;

   double default0 = 0.0;
   params->get_value(plugin, 0u, &default0);
   clap_param_info_t pinfo;
   check(params->get_info(plugin, 0u, &pinfo), "param get_info");
   check(fabs(default0 - pinfo.default_value) < 1e-9, "param 0 value equals its default");
   printf("param0: %s default %.6f\n", pinfo.name, pinfo.default_value);
   char text[64] = {0};
   double parsed = -1.0;
   check(params->value_to_text(plugin, 0u, 0.25, text, sizeof(text)) && strlen(text) > 0u, "value_to_text");
   check(params->text_to_value(plugin, 0u, text, &parsed) && fabs(parsed - 0.25) < 1e-3, "text_to_value round trip");

   const uint32_t N = 256u;
   float l[256], r[256];
   float *chans[2] = { l, r };
   clap_audio_buffer_t out;
   memset(&out, 0, sizeof(out));
   out.data32 = chans;
   out.channel_count = 2u;
   clap_process_t proc;
   memset(&proc, 0, sizeof(proc));
   proc.frames_count = N;
   proc.audio_outputs = &out;
   proc.audio_outputs_count = 1u;

   /* Sample-accurate note on at frame 32: first 32 samples silent, then sound. */
   clap_event_header_t *e1 = (clap_event_header_t *)mk_note(CLAP_EVENT_NOTE_ON, 32u, 60, 1.0);
   clap_event_header_t *evs1[1] = { e1 };
   evlist l1; memset(&l1, 0, sizeof(l1));
   clap_input_events_t ie1 = { &l1, ev_size, ev_get };
   l1.api = &ie1; l1.evs = evs1; l1.n = 1u;
   proc.in_events = &ie1;
   for (uint32_t i = 0u; i < N; i++) l[i] = r[i] = 0.0f;
   clap_process_status st = plugin->process(plugin, &proc);
   check(st == CLAP_PROCESS_CONTINUE, "process returns CONTINUE");
   float first = 0.0f, later = 0.0f;
   for (uint32_t i = 0u; i < 32u; i++) if (fabsf(l[i]) > first) first = fabsf(l[i]);
   for (uint32_t i = 32u; i < N; i++) if (fabsf(l[i]) > later) later = fabsf(l[i]);
   check(first == 0.0f, "frames before note-on are silent");
   check(later > 0.001f, "note-on produces audio");

   double held_energy = 0.0;
   bool finite = true;
   proc.in_events = NULL;
   for (int b = 0; b < 40; b++) {
      proc.steady_time += N;
      for (uint32_t i = 0u; i < N; i++) l[i] = r[i] = 0.0f;
      plugin->process(plugin, &proc);
      for (uint32_t i = 0u; i < N; i++) {
         held_energy += (double)l[i] * l[i];
         if (!isfinite(l[i]) || !isfinite(r[i]) || l[i] != r[i]) finite = false;
      }
   }
   check(finite, "held note output is finite and stereo-identical");
   check(sqrt(held_energy / (40.0 * N)) > 0.005, "held note keeps sounding");
   printf("held rms %.4f\n", sqrt(held_energy / (40.0 * N)));

   /* Note off: releases to silence. */
   clap_event_header_t *e2 = (clap_event_header_t *)mk_note(CLAP_EVENT_NOTE_OFF, 0u, 60, 0.0);
   clap_event_header_t *evs2[1] = { e2 };
   evlist l2; memset(&l2, 0, sizeof(l2));
   clap_input_events_t ie2 = { &l2, ev_size, ev_get };
   l2.api = &ie2; l2.evs = evs2; l2.n = 1u;
   proc.in_events = &ie2;
   plugin->process(plugin, &proc);
   proc.in_events = NULL;
   for (int b = 0; b < 500; b++) { proc.steady_time += N; plugin->process(plugin, &proc); }
   float tail = 0.0f;
   for (uint32_t i = 0u; i < N; i++) if (fabsf(l[i]) > tail) tail = fabsf(l[i]);
   check(tail < 1e-4f, "note-off releases to silence");

   /* MIDI note-on encoding. */
   clap_event_midi_t *me = (clap_event_midi_t *)mk_event(CLAP_EVENT_MIDI, 0u, sizeof(clap_event_midi_t), 0);
   me->port_index = 0u; me->data[0] = 0x90u; me->data[1] = 64u; me->data[2] = 100u;
   clap_event_header_t *evs3[1] = { (clap_event_header_t *)me };
   evlist l3; memset(&l3, 0, sizeof(l3));
   clap_input_events_t ie3 = { &l3, ev_size, ev_get };
   l3.api = &ie3; l3.evs = evs3; l3.n = 1u;
   proc.in_events = &ie3;
   plugin->process(plugin, &proc);
   float midi_peak = 0.0f;
   for (uint32_t i = 0u; i < N; i++) if (fabsf(l[i]) > midi_peak) midi_peak = fabsf(l[i]);
   check(midi_peak > 0.001f, "MIDI note-on produces audio");
   proc.in_events = NULL;

   /* Mono output buffer. */
   clap_audio_buffer_t mono;
   memset(&mono, 0, sizeof(mono));
   float monobuf[256];
   float *mono_chans[1] = { monobuf };
   mono.data32 = mono_chans;
   mono.channel_count = 1u;
   proc.audio_outputs = &mono;
   plugin->process(plugin, &proc);
   bool mono_finite = true;
   for (uint32_t i = 0u; i < N; i++) if (!isfinite(monobuf[i])) mono_finite = false;
   check(mono_finite, "mono output buffer works");
   proc.audio_outputs = &out;

   /* Parameter flush updates a value. */
   clap_event_header_t *pe = (clap_event_header_t *)mk_param(0u, 0u, 0.125);
   clap_event_header_t *evs4[1] = { pe };
   evlist l4; memset(&l4, 0, sizeof(l4));
   clap_input_events_t ie4 = { &l4, ev_size, ev_get };
   l4.api = &ie4; l4.evs = evs4; l4.n = 1u;
   params->flush(plugin, &ie4, NULL);
   double flushed = -1.0;
   params->get_value(plugin, 0u, &flushed);
   check(fabs(flushed - 0.125) < 1e-9, "params.flush applies PARAM_VALUE");
   /* Restore default via a process PARAM_VALUE event. */
   clap_event_header_t *pe2 = (clap_event_header_t *)mk_param(0u, 0u, default0);
   clap_event_header_t *evs5[1] = { pe2 };
   evlist l5; memset(&l5, 0, sizeof(l5));
   clap_input_events_t ie5 = { &l5, ev_size, ev_get };
   l5.api = &ie5; l5.evs = evs5; l5.n = 1u;
   proc.in_events = &ie5;
   plugin->process(plugin, &proc);
   proc.in_events = NULL;
   params->get_value(plugin, 0u, &flushed);
   check(fabs(flushed - default0) < 1e-9, "process PARAM_VALUE applies at sample offsets");

   /* State save / load round trip. */
   if (state) {
      params->flush(plugin, &ie4, NULL);
      membuf saved; memset(&saved, 0, sizeof(saved));
      clap_ostream_t os = { &saved, mem_write };
      check(state->save(plugin, &os) && saved.len == 4u + (size_t)param_count * 8u, "state save writes magic + params");
      params->flush(plugin, &ie5, NULL);
      double after_reset = 0.0;
      params->get_value(plugin, 0u, &after_reset);
      check(fabs(after_reset - default0) < 1e-9, "param reset before load");
      membuf in = saved;
      clap_istream_t is = { &in, mem_read };
      check(state->load(plugin, &is), "state load");
      params->get_value(plugin, 0u, &flushed);
      check(fabs(flushed - 0.125) < 1e-9, "state load restores saved params");
      membuf saved2; memset(&saved2, 0, sizeof(saved2));
      clap_ostream_t os2 = { &saved2, mem_write };
      check(state->save(plugin, &os2) && saved2.len == saved.len && memcmp(saved.data, saved2.data, saved.len) == 0, "state save is byte-for-byte reproducible");
      membuf empty; memset(&empty, 0, sizeof(empty));
      clap_istream_t is_empty = { &empty, mem_read };
      check(!state->load(plugin, &is_empty), "state load rejects empty stream");
      /* SMDF is the marker ScoreToDAW embeds in Bitwig .clap-preset state files. */
      membuf smdf; memset(&smdf, 0, sizeof(smdf));
      memcpy(smdf.data, "SMDF", 4u); smdf.len = 4u;
      clap_istream_t is_smdf = { &smdf, mem_read };
      check(state->load(plugin, &is_smdf), "state load accepts SMDF default-state marker");
      params->get_value(plugin, 0u, &flushed);
      check(fabs(flushed - 0.125) < 1e-9, "SMDF state load keeps params");
   }

   /* clap.preset-load (Bitwig DAWproject .clap-preset state files). */
   const clap_plugin_preset_load_t *preset_load = (const clap_plugin_preset_load_t *)plugin->get_extension(plugin, CLAP_EXT_PRESET_LOAD);
   const clap_plugin_preset_load_t *preset_load_compat = (const clap_plugin_preset_load_t *)plugin->get_extension(plugin, CLAP_EXT_PRESET_LOAD_COMPAT);
   check(preset_load != NULL, "preset-load extension");
   check(preset_load_compat == preset_load, "preset-load draft compat id");
   if (preset_load) {
      char path[256];
      snprintf(path, sizeof(path), "/tmp/clap_host_preset_%ld.clap-preset", (long)getpid());
      params->flush(plugin, &ie4, NULL);
      FILE *pf = fopen(path, "wb");
      check(pf != NULL, "create SMDF preset file");
      if (pf) {
         fwrite("SMDF", 1u, 4u, pf);
         fclose(pf);
         check(preset_load->from_location(plugin, 0u, path, NULL), "preset-load accepts ScoreToDAW SMDF marker");
         params->get_value(plugin, 0u, &flushed);
         check(fabs(flushed - 0.125) < 1e-9, "SMDF preset keeps current params");
         /* Now write an SMP1 state preset with param0 = 0.625. */
         double vals[64];
         uint32_t nv = param_count < 64u ? param_count : 64u;
         for (uint32_t i = 0u; i < nv; i++) vals[i] = (i == 0u) ? 0.625 : default0;
         pf = fopen(path, "wb");
         if (pf) {
            fwrite("SMP1", 1u, 4u, pf);
            fwrite(vals, sizeof(double), nv, pf);
            fclose(pf);
            check(preset_load->from_location(plugin, 0u, path, NULL), "preset-load accepts SMP1 state preset");
            params->get_value(plugin, 0u, &flushed);
            check(fabs(flushed - 0.625) < 1e-9, "SMP1 preset loads params");
         }
         remove(path);
         check(!preset_load->from_location(plugin, 0u, "/tmp/clap_host_missing_preset.clap-preset", NULL), "preset-load rejects missing file");
      }
   }

   plugin->stop_processing(plugin);
   plugin->deactivate(plugin);
   plugin->destroy(plugin);
   entry->deinit();
   if (failures == 0) {
      printf("ALL CHECKS PASSED\n");
      return 0;
   }
   fprintf(stderr, "%d check(s) failed\n", failures);
   return 1;
}
