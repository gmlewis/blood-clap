/* Minimal standalone CLAP host for the ModalGong plugin.
 * cc -std=c11 -Ivendor/clap/include tests/modal_host.c -ldl -o /tmp/modal_host
 * /tmp/modal_host path/to/ModalGong.clap/Contents/MacOS/ModalGong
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
   if (!ok) { fprintf(stderr, "FAIL: %s\n", what); failures++; }
   else printf("ok: %s\n", what);
}
static const void *host_get_ext(const clap_host_t *h, const char *id) { (void)h; (void)id; return NULL; }
typedef struct { const clap_input_events_t *api; clap_event_header_t **evs; uint32_t n; } evlist;
static uint32_t ev_size(const clap_input_events_t *l) { return ((evlist *)l->ctx)->n; }
static const clap_event_header_t *ev_get(const clap_input_events_t *l, uint32_t i) { return ((evlist *)l->ctx)->evs[i]; }
typedef struct { unsigned char data[4096]; size_t len, pos; } membuf;
static int64_t mem_write(const clap_ostream_t *s, const void *b, uint64_t n) {
   membuf *m = (membuf *)s->ctx;
   if (m->len + n > sizeof(m->data)) return -1;
   memcpy(m->data + m->len, b, (size_t)n); m->len += (size_t)n; return (int64_t)n;
}
static int64_t mem_read(const clap_istream_t *s, void *b, uint64_t n) {
   membuf *m = (membuf *)s->ctx;
   if (m->pos >= m->len) return 0;
   uint64_t left = m->len - m->pos;
   if (n > left) n = left;
   memcpy(b, m->data + m->pos, (size_t)n); m->pos += (size_t)n; return (int64_t)n;
}
static clap_event_note_t *mk_note(uint16_t type, uint32_t time, int16_t key, double vel) {
   clap_event_note_t *e = calloc(1u, sizeof(*e));
   e->header.size = sizeof(*e); e->header.time = time;
   e->header.space_id = CLAP_CORE_EVENT_SPACE_ID; e->header.type = type;
   e->note_id = -1; e->key = key; e->velocity = vel; return e;
}
static clap_event_param_value_t *mk_param(clap_id id, uint32_t time, double v) {
   clap_event_param_value_t *e = calloc(1u, sizeof(*e));
   e->header.size = sizeof(*e); e->header.time = time;
   e->header.space_id = CLAP_CORE_EVENT_SPACE_ID; e->header.type = CLAP_EVENT_PARAM_VALUE;
   e->param_id = id; e->note_id = -1; e->port_index = -1; e->channel = -1; e->key = -1; e->value = v;
   return e;
}

int main(int argc, char **argv) {
   if (argc < 2) { fprintf(stderr, "usage: %s plugin-binary\n", argv[0]); return 2; }
   void *lib = dlopen(argv[1], RTLD_NOW);
   if (!lib) { fprintf(stderr, "dlopen failed: %s\n", dlerror()); return 1; }
   const clap_plugin_entry_t *entry = (const clap_plugin_entry_t *)dlsym(lib, "clap_entry");
   check(entry != NULL, "clap_entry found");
   if (!entry) return 1;
   check(entry->init(argv[1]), "entry init");
   const clap_plugin_factory_t *fac = (const clap_plugin_factory_t *)entry->get_factory(CLAP_PLUGIN_FACTORY_ID);
   check(fac != NULL && fac->get_plugin_count(fac) == 1u, "plugin factory has one plugin");
   const clap_plugin_descriptor_t *desc = fac->get_plugin_descriptor(fac, 0u);
   clap_host_t host; memset(&host, 0, sizeof(host));
   host.clap_version = CLAP_VERSION; host.name = "modal_host"; host.vendor = "test"; host.url = ""; host.version = "1";
   host.get_extension = host_get_ext;
   const clap_plugin_t *plugin = fac->create_plugin(fac, &host, desc->id);
   check(plugin != NULL, "create_plugin");
   if (!plugin) return 1;
   check(plugin->init(plugin), "plugin init");
   check(plugin->activate(plugin, 48000.0, 64u, 4096u), "activate 48k");
   check(plugin->start_processing(plugin), "start_processing");
   const clap_plugin_audio_ports_t *ap = (const clap_plugin_audio_ports_t *)plugin->get_extension(plugin, CLAP_EXT_AUDIO_PORTS);
   check(ap != NULL && ap->count(plugin, false) == 1u, "stereo output port");
   const clap_plugin_params_t *params = (const clap_plugin_params_t *)plugin->get_extension(plugin, CLAP_EXT_PARAMS);
   uint32_t pc = params ? params->count(plugin) : 0u;
   check(params != NULL && pc >= 12u, "macro parameters");
   if (!params) return 1;
   const clap_plugin_state_t *state = (const clap_plugin_state_t *)plugin->get_extension(plugin, CLAP_EXT_STATE);
   check(state != NULL, "state extension");
   const clap_plugin_preset_load_t *pload = (const clap_plugin_preset_load_t *)plugin->get_extension(plugin, CLAP_EXT_PRESET_LOAD);
   check(pload != NULL, "preset-load extension");
   const clap_plugin_voice_info_t *vinfo = (const clap_plugin_voice_info_t *)plugin->get_extension(plugin, CLAP_EXT_VOICE_INFO);
   clap_voice_info_t vi; memset(&vi, 0, sizeof(vi));
   check(vinfo != NULL && vinfo->get(plugin, &vi) && vi.voice_count >= 16u && vi.voice_capacity >= vi.voice_count,
         "voice-info reports polyphony (>=16 voices)");
   const uint32_t N = 512u;
   float l[512], r[512]; float *chans[2] = { l, r };
   clap_audio_buffer_t out; memset(&out, 0, sizeof(out)); out.data32 = chans; out.channel_count = 2u;
   clap_process_t proc; memset(&proc, 0, sizeof(proc)); proc.frames_count = N;
   proc.audio_outputs = &out; proc.audio_outputs_count = 1u;
   clap_event_note_t *n1 = mk_note(CLAP_EVENT_NOTE_ON, 0u, 38, 1.0);
   clap_event_header_t *evs[2] = { (clap_event_header_t *)n1, NULL };
   evlist el; memset(&el, 0, sizeof(el)); el.evs = evs; el.n = 1u;
   clap_input_events_t ie; memset(&ie, 0, sizeof(ie)); ie.ctx = &el; ie.size = ev_size; ie.get = ev_get;
   proc.in_events = &ie;
   for (uint32_t i = 0u; i < N; i++) l[i] = r[i] = 0.0f;
   check(plugin->process(plugin, &proc) == CLAP_PROCESS_CONTINUE, "process returns CONTINUE");
   double energy = 0.0, diff = 0.0; bool finite = true;
   for (uint32_t i = 0u; i < N; i++) { energy += (double)l[i] * l[i]; diff += fabs((double)l[i] - r[i]); if (!isfinite(l[i]) || !isfinite(r[i])) finite = false; }
   check(finite, "note output finite");
   check(sqrt(energy / N) > 0.001, "note-on produces sound");
   check(diff > 1e-5, "stereo channels differ (stereo modal gains)");
   proc.in_events = NULL;
   double hold_energy = 0.0;
   for (int b = 0; b < 40; b++) { proc.steady_time += N; plugin->process(plugin, &proc); for (uint32_t i = 0u; i < N; i++) { hold_energy += (double)l[i] * l[i]; if (!isfinite(l[i])) finite = false; } }
   check(finite && sqrt(hold_energy / (40.0 * N)) > 0.0005, "held note keeps ringing");
   /* second note while the first is held; releasing only the second must leave the first */
   clap_event_note_t *n2 = mk_note(CLAP_EVENT_NOTE_ON, 0u, 45, 0.8);
   evs[0] = (clap_event_header_t *)n2; el.n = 1u; proc.in_events = &ie;
   plugin->process(plugin, &proc);
   proc.in_events = NULL;
   for (int b = 0; b < 20; b++) { proc.steady_time += N; plugin->process(plugin, &proc); }
   clap_event_note_t *off2 = mk_note(CLAP_EVENT_NOTE_OFF, 0u, 45, 0.0);
   evs[0] = (clap_event_header_t *)off2; el.n = 1u; proc.in_events = &ie;
   plugin->process(plugin, &proc);
   proc.in_events = NULL;
   double poly_energy = 0.0;
   for (int b = 0; b < 600; b++) {
      proc.steady_time += N; plugin->process(plugin, &proc);
      for (uint32_t i = 0u; i < N; i++) poly_energy += (double)l[i] * l[i];
   }
   check(sqrt(poly_energy / (600.0 * N)) > 0.0002,
         "first held note keeps sounding while second note is played and released");
   clap_event_note_t *off1 = mk_note(CLAP_EVENT_NOTE_OFF, 0u, 38, 0.0);
   evs[0] = (clap_event_header_t *)off1; el.n = 1u; proc.in_events = &ie;
   plugin->process(plugin, &proc);
   proc.in_events = NULL;
   for (int b = 0; b < 600; b++) { proc.steady_time += N; plugin->process(plugin, &proc); }
   float peak = 0.0f; for (uint32_t i = 0u; i < N; i++) if (fabsf(l[i]) > peak) peak = fabsf(l[i]);
   check(peak < 0.02f, "note-off damping releases to silence");
   /* param automation: volume 0 silences a new note */
   clap_event_param_value_t *pv = mk_param(0u, 0u, 0.0);
   evs[0] = (clap_event_header_t *)pv; el.n = 1u; proc.in_events = &ie;
   plugin->process(plugin, &proc);
   params->flush(plugin, &ie, NULL);
   proc.in_events = NULL;
   clap_event_note_t *n3 = mk_note(CLAP_EVENT_NOTE_ON, 0u, 38, 1.0);
   evs[0] = (clap_event_header_t *)n3; el.n = 1u; proc.in_events = &ie;
   plugin->process(plugin, &proc);
   proc.in_events = NULL;
   float p3 = 0.0f; for (uint32_t i = 0u; i < N; i++) if (fabsf(l[i]) > p3) p3 = fabsf(l[i]);
   check(p3 < 1e-4f, "volume parameter 0 silences output");
   /* state round trip */
   if (state) {
      double v = 0.0; params->get_value(plugin, 0u, &v);
      membuf saved; memset(&saved, 0, sizeof(saved));
      clap_ostream_t os = { &saved, mem_write };
      check(state->save(plugin, &os) && saved.len == 4u + (size_t)pc * 8u, "state save MGP1 + params");
      membuf in = saved; clap_istream_t is = { &in, mem_read };
      check(state->load(plugin, &is), "state load");
      double v2 = -1.0; params->get_value(plugin, 0u, &v2);
      check(fabs(v2 - v) < 1e-9, "state load preserves params");
   }
   /* preset-load file smoke test */
   if (pload) {
      char path[256]; snprintf(path, sizeof(path), "/tmp/modal_host_%ld.clap-preset", (long)getpid());
      FILE *f = fopen(path, "wb"); check(f != NULL, "create MGP1 preset");
      if (f) {
         double vals[64]; uint32_t nv = pc < 64u ? pc : 64u;
         for (uint32_t i = 0; i < nv; i++) vals[i] = 0.5;
         fwrite("MGP1", 1u, 4u, f); fwrite(vals, sizeof(double), nv, f); fclose(f);
         check(pload->from_location(plugin, 0u, path, NULL), "preset-load accepts MGP1");
         remove(path);
      }
      check(!pload->from_location(plugin, 0u, "/tmp/modal_host_missing.clap-preset", NULL), "preset-load rejects missing file");
   }
   plugin->stop_processing(plugin); plugin->deactivate(plugin); plugin->destroy(plugin);
   entry->deinit();
   if (failures == 0) { printf("ALL CHECKS PASSED\n"); return 0; }
   fprintf(stderr, "%d check(s) failed\n", failures); return 1;
}
