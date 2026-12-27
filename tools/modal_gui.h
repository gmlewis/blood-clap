#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

#define MG_GUI_WIDTH  1040u
#define MG_GUI_HEIGHT 660u

typedef struct mg_gui_callbacks {
   void *ctx;
   uint32_t n_params;
   const char *const *names;
   const double *defaults;
   void (*get_params)(void *ctx, double *out_values);
   void (*set_param)(void *ctx, uint32_t index, double value);
   void (*test_note)(void *ctx, int32_t key, double velocity);
   void (*closed)(void *ctx);
   const char *title;
} mg_gui_callbacks;

typedef struct mg_gui mg_gui;

mg_gui *mg_gui_create(const mg_gui_callbacks *cb);
void mg_gui_destroy(mg_gui *g);
bool mg_gui_set_parent(mg_gui *g, void *parent_nsview);
bool mg_gui_set_transient(mg_gui *g, void *parent_nsview);
void mg_gui_suggest_title(mg_gui *g, const char *title);
bool mg_gui_show(mg_gui *g);
bool mg_gui_hide(mg_gui *g);
bool mg_gui_is_visible(mg_gui *g);
bool mg_gui_has_parent(mg_gui *g);
void mg_gui_get_size(uint32_t *w, uint32_t *h);
