/* Minimal X11 CLAP GUI host for the Linux Blood pkg/ui modal plugin GUI.
 * cc -O2 -Ivendor/clap/include tests/gui_host_linux.c -lX11 -lm -ldl -o /tmp/clap_gui_host
 * Run under Xvfb; xdotool click at (640,55) exercises knob IPC.
 * Env GUI_HOST_NO_CLICK=1 skips the knob-change assertion (lifecycle-only smoke test).
 */
#include <X11/Xlib.h>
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
static int rescans = 0;
static int flush_reqs = 0;
static int proc_reqs = 0;
static void check(bool ok, const char *what) {
  if (!ok) { fprintf(stderr, "FAIL: %s\n", what); failures++; }
  else printf("ok: %s\n", what);
}
static void rescan(const clap_host_t *h, clap_param_rescan_flags f) { (void)h; (void)f; rescans++; }
static void clear_p(const clap_host_t *h, clap_id id, clap_param_clear_flags f) { (void)h; (void)id; (void)f; }
static void req_flush(const clap_host_t *h) { (void)h; flush_reqs++; }
static const clap_host_params_t hp = { rescan, clear_p, req_flush };
static void req_proc(const clap_host_t *h) { (void)h; proc_reqs++; }
static const void *host_get_ext(const clap_host_t *h, const char *id) {
  (void)h;
  if (id && strcmp(id, CLAP_EXT_PARAMS) == 0) return &hp;
  return NULL;
}
int main(int argc, char **argv) {
  if (argc < 2) return 2;
  Display *dpy = XOpenDisplay(NULL);
  if (!dpy) { fprintf(stderr, "no display\n"); return 1; }
  int scr = DefaultScreen(dpy);
  Window parent = XCreateSimpleWindow(dpy, RootWindow(dpy, scr), 0, 0, 1040, 660, 0, 0, 0x101010);
  XStoreName(dpy, parent, "TestHostParent");
  XMapWindow(dpy, parent);
  XFlush(dpy);
  void *lib = dlopen(argv[1], RTLD_NOW);
  if (!lib) { fprintf(stderr, "dlopen: %s\n", dlerror()); return 1; }
  const clap_plugin_entry_t *entry = (const clap_plugin_entry_t *)dlsym(lib, "clap_entry");
  if (!entry || !entry->init(argv[1])) return 1;
  const clap_plugin_factory_t *fac = (const clap_plugin_factory_t *)entry->get_factory(CLAP_PLUGIN_FACTORY_ID);
  const clap_plugin_descriptor_t *desc = fac->get_plugin_descriptor(fac, 0);
  clap_host_t host; memset(&host, 0, sizeof(host));
  host.clap_version = CLAP_VERSION; host.name = "gui_host"; host.vendor = "test"; host.url = ""; host.version = "1";
  host.get_extension = host_get_ext;
  host.request_process = req_proc;
  const clap_plugin_t *plugin = fac->create_plugin(fac, &host, desc->id);
  check(plugin != NULL, "create_plugin");
  if (!plugin || !plugin->init(plugin)) return 1;
  const clap_plugin_params_t *params = (const clap_plugin_params_t *)plugin->get_extension(plugin, CLAP_EXT_PARAMS);
  uint32_t pc = params ? params->count(plugin) : 0;
  const clap_plugin_gui_t *gui = (const clap_plugin_gui_t *)plugin->get_extension(plugin, CLAP_EXT_GUI);
  check(gui != NULL, "clap.gui extension present");
  if (!gui) return 1;
  check(gui->is_api_supported(plugin, CLAP_WINDOW_API_X11, false), "X11 embedded GUI supported");
  check(gui->create(plugin, CLAP_WINDOW_API_X11, false), "gui create");
  uint32_t w = 0, h = 0; check(gui->get_size(plugin, &w, &h) && w == 1040 && h == 660, "gui get_size 1040x660");
  clap_window_t win; memset(&win, 0, sizeof(win)); win.api = CLAP_WINDOW_API_X11; win.x11 = (clap_xwnd)parent;
  check(gui->set_parent(plugin, &win), "gui set_parent X11");
  check(gui->show(plugin), "gui show");
  printf("SHOWN pid=%d\n", (int)getpid()); fflush(stdout);
  double v0 = -1, v1 = -1;
  for (int i = 0; i < 60; i++) {
    usleep(100000);
    if (params) params->get_value(plugin, 0, &v0);
    if (i == 25) printf("P0_AT_2.5S %.6f rescans=%d flush=%d proc=%d\n", v0, rescans, flush_reqs, proc_reqs);
    if (i == 55) printf("P0_AT_5.5S %.6f rescans=%d flush=%d proc=%d\n", v0, rescans, flush_reqs, proc_reqs);
  }
  v1 = v0;
  if (getenv("GUI_HOST_NO_CLICK") == NULL) {
    check(fabs(v1 - 0.5) > 1e-4, "knob drag/click changed param 0 via GUI IPC");
    check(rescans > 0 || flush_reqs > 0 || proc_reqs > 0, "host param callbacks invoked");
  }
  check(gui->hide(plugin), "gui hide");
  check(gui->show(plugin), "gui show again");
  usleep(500000);
  gui->destroy(plugin);
  printf("ok: gui destroy\n");
  plugin->destroy(plugin);
  entry->deinit();
  XDestroyWindow(dpy, parent); XCloseDisplay(dpy);
  printf(failures == 0 ? "ALL CHECKS PASSED\n" : "%d FAILED\n", failures);
  return failures == 0 ? 0 : 1;
}
