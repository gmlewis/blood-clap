/*
 * Linux CLAP GUI backend: spawns the Blood pkg/ui modal_gui_linux helper as a sibling
 * executable and embeds its X11 window into the host's parent XID (XEmbed) when provided,
 * or lets it open a floating window. Param state and knob/test events move through two
 * small files in a per-instance temporary directory; a poller thread bridges GUI events
 * back to the plugin's atomic params and host callbacks.
 */
#define _GNU_SOURCE
#include "modal_gui.h"
#include <dlfcn.h>
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

struct mg_gui {
   mg_gui_callbacks cb;
   uint32_t n_params;
   char dir[512];
   char state_path[600];
   char state_tmp[620];
   char event_path[600];
   char hero_path[700];
   char helper_path[700];
   uint64_t parent_xid;
   pid_t pid;
   pthread_t tid;
   pthread_mutex_t lock;
   int poller_started;
   int running;
   int stop;
   int suppress_closed;
   int visible;
   unsigned long last_event_seq;
   unsigned long ack_seq;
};

static unsigned long g_instance_counter = 0;

static void sleep_ms(int ms) {
   struct timespec ts;
   ts.tv_sec = ms / 1000;
   ts.tv_nsec = (long)(ms % 1000) * 1000000L;
   nanosleep(&ts, NULL);
}

static void write_state_file(mg_gui *g) {
   if (!g || !g->cb.get_params) return;
   double vals[64];
   uint32_t n = g->n_params < 64u ? g->n_params : 64u;
   memset(vals, 0, sizeof(vals));
   g->cb.get_params(g->cb.ctx, vals);
   FILE *f = fopen(g->state_tmp, "wb");
   if (!f) return;
   fprintf(f, "%lu\n", g->ack_seq);
   for (uint32_t i = 0u; i < n; i++) fprintf(f, "%.6f%s", vals[i], i + 1u < n ? " " : "\n");
   fclose(f);
   rename(g->state_tmp, g->state_path);
}

static void stop_helper(mg_gui *g) {
   if (g->pid > 0) {
      g->suppress_closed = 1;
      kill(g->pid, SIGTERM);
      int st = 0;
      for (int i = 0; i < 200; i++) {
         pid_t r = waitpid(g->pid, &st, WNOHANG);
         if (r == g->pid || r < 0) break;
         sleep_ms(5);
      }
      if (waitpid(g->pid, &st, WNOHANG) == 0) {
         kill(g->pid, SIGKILL);
         waitpid(g->pid, &st, 0);
      }
      g->pid = 0;
      g->suppress_closed = 0;
   }
   g->running = 0;
   g->visible = 0;
}

static void *poller_thread(void *arg) {
   mg_gui *g = (mg_gui *)arg;
   int ticks = 0;
   while (!g->stop) {
      int got_event = 0;
      FILE *ef = fopen(g->event_path, "rb");
      if (ef) {
         char line[256];
         if (fgets(line, sizeof(line), ef)) {
            unsigned long seq = 0;
            char kind = 0;
            int consumed = 0;
            if (sscanf(line, "%lu %c%n", &seq, &kind, &consumed) == 2 && seq > g->last_event_seq) {
               const char *rest = line + consumed;
               if (kind == 'P') {
                  unsigned idx = 0;
                  double val = 0.0;
                  if (sscanf(rest, "%u %lf", &idx, &val) == 2 && idx < g->n_params) {
                     if (g->cb.set_param) g->cb.set_param(g->cb.ctx, idx, val);
                     got_event = 1;
                  }
               } else if (kind == 'T') {
                  int key = 60;
                  double vel = 1.0;
                  if (sscanf(rest, "%d %lf", &key, &vel) >= 1) {
                     if (g->cb.test_note) g->cb.test_note(g->cb.ctx, key, vel);
                     got_event = 1;
                  }
               }
               g->last_event_seq = seq;
               g->ack_seq = seq;
            }
         }
         fclose(ef);
      }
      if (got_event) write_state_file(g);
      if ((++ticks % 5) == 0) write_state_file(g);
      if (g->pid > 0) {
         int st = 0;
         pid_t r = waitpid(g->pid, &st, WNOHANG);
         if (r == g->pid) {
            g->pid = 0;
            g->running = 0;
            g->visible = 0;
            if (!g->suppress_closed && g->cb.closed) g->cb.closed(g->cb.ctx);
         }
      }
      sleep_ms(10);
   }
   return NULL;
}

static void make_sibling_path(char *dst, size_t cap, const char *dir, const char *base, const char *suffix) {
   size_t dl = strlen(dir), bl = strlen(base), sl = strlen(suffix);
   if (dl + bl + sl >= cap) {
      if (cap > 0u) dst[0] = 0;
      return;
   }
   memcpy(dst, dir, dl);
   memcpy(dst + dl, base, bl);
   memcpy(dst + dl + bl, suffix, sl + 1u);
}

static void find_siblings(mg_gui *g) {
   Dl_info info;
   if (!dladdr((void *)&mg_gui_create, &info) || !info.dli_fname) return;
   char path[512];
   snprintf(path, sizeof(path), "%s", info.dli_fname);
   char *slash = strrchr(path, '/');
   char *base = slash ? slash + 1 : path;
   char *dot = strrchr(base, '.');
   if (dot && dot != base) *dot = 0;
   char dir[512];
   size_t dlen = slash ? (size_t)(slash - path + 1) : 0u;
   if (dlen >= sizeof(dir)) dlen = sizeof(dir) - 1u;
   memcpy(dir, path, dlen);
   dir[dlen] = 0;
   make_sibling_path(g->helper_path, sizeof(g->helper_path), dir, base, "-gui");
   make_sibling_path(g->hero_path, sizeof(g->hero_path), dir, base, ".rgba");
}

mg_gui *mg_gui_create(const mg_gui_callbacks *cb) {
   if (!cb) return NULL;
   mg_gui *g = (mg_gui *)calloc(1u, sizeof(*g));
   if (!g) return NULL;
   g->cb = *cb;
   g->n_params = cb->n_params;
   if (g->n_params > 64u) g->n_params = 64u;
   pthread_mutex_init(&g->lock, NULL);
   unsigned long id = __sync_fetch_and_add(&g_instance_counter, 1u);
   snprintf(g->dir, sizeof(g->dir), "/tmp/modal-gui-%ld-%lu", (long)getpid(), id);
   mkdir(g->dir, 0700);
   snprintf(g->state_path, sizeof(g->state_path), "%s/state.txt", g->dir);
   snprintf(g->state_tmp, sizeof(g->state_tmp), "%s/state.tmp", g->dir);
   snprintf(g->event_path, sizeof(g->event_path), "%s/event.txt", g->dir);
   find_siblings(g);
   write_state_file(g);
   return g;
}

void mg_gui_destroy(mg_gui *g) {
   if (!g) return;
   g->stop = 1;
   if (g->poller_started) {
      pthread_join(g->tid, NULL);
      g->poller_started = 0;
   }
   stop_helper(g);
   unlink(g->state_path);
   unlink(g->state_tmp);
   unlink(g->event_path);
   rmdir(g->dir);
   pthread_mutex_destroy(&g->lock);
   free(g);
}

bool mg_gui_set_parent(mg_gui *g, void *parent_x11) {
   if (!g) return false;
   g->parent_xid = (uint64_t)(uintptr_t)parent_x11;
   return true;
}

bool mg_gui_set_transient(mg_gui *g, void *parent_x11) {
   (void)g; (void)parent_x11;
   return true;
}

void mg_gui_suggest_title(mg_gui *g, const char *title) {
   (void)g; (void)title;
}

bool mg_gui_show(mg_gui *g) {
   if (!g) return false;
   if (g->running) { g->visible = 1; return true; }
   if (access(g->helper_path, X_OK) != 0) return false;
   write_state_file(g);
   unlink(g->event_path);
   g->last_event_seq = 0;
   g->ack_seq = 0;
   write_state_file(g);
   pid_t pid = fork();
   if (pid < 0) return false;
   if (pid == 0) {
      char nbuf[16];
      snprintf(nbuf, sizeof(nbuf), "%u", g->n_params);
      setenv("MODAL_GUI_NPARAMS", nbuf, 1);
      if (g->cb.title && g->cb.title[0]) setenv("MODAL_GUI_TITLE", g->cb.title, 1);
      else unsetenv("MODAL_GUI_TITLE");
      setenv("MODAL_GUI_DIR", g->dir, 1);
      if (access(g->hero_path, R_OK) == 0) setenv("MODAL_GUI_HERO", g->hero_path, 1);
      else unsetenv("MODAL_GUI_HERO");
      if (g->parent_xid != 0u) {
         char xbuf[32];
         snprintf(xbuf, sizeof(xbuf), "0x%lx", (unsigned long)g->parent_xid);
         setenv("BLOOD_UI_X11_PARENT", xbuf, 1);
      } else {
         unsetenv("BLOOD_UI_X11_PARENT");
      }
      execl(g->helper_path, g->helper_path, (char *)NULL);
      _exit(127);
   }
   g->pid = pid;
   g->running = 1;
   g->visible = 1;
   if (!g->poller_started) {
      g->stop = 0;
      if (pthread_create(&g->tid, NULL, poller_thread, g) == 0) g->poller_started = 1;
   }
   return true;
}

bool mg_gui_hide(mg_gui *g) {
   if (!g) return false;
   stop_helper(g);
   return true;
}

bool mg_gui_is_visible(mg_gui *g) { return g && g->visible; }
bool mg_gui_has_parent(mg_gui *g) { return g && g->parent_xid != 0u; }
void mg_gui_get_size(uint32_t *w, uint32_t *h) {
   if (w) *w = MG_GUI_WIDTH;
   if (h) *h = MG_GUI_HEIGHT;
}
