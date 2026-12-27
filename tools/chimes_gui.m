// Modal Gong plugin UI (AppKit / CoreGraphics).  Embedded into the host's Cocoa view
// (Bitwig, etc.) or shown in its own floating NSWindow (CLAP Harness).
#import <Cocoa/Cocoa.h>
#import <QuartzCore/QuartzCore.h>
#include <math.h>
#include <string.h>
#include "modal_gui.h"
#include "hero_image.h"

static const CGFloat kGW = MG_GUI_WIDTH;
static const CGFloat kGH = MG_GUI_HEIGHT;

static inline NSRect top_rect(CGFloat x, CGFloat top, CGFloat w, CGFloat h) {
   return NSMakeRect(x, kGH - top - h, w, h);
}
static inline CGPoint top_pt(CGFloat x, CGFloat top) {
   return CGPointMake(x, kGH - top);
}

static NSColor *col255(CGFloat r, CGFloat g, CGFloat b, CGFloat a) {
   return [NSColor colorWithCalibratedRed:r/255.0 green:g/255.0 blue:b/255.0 alpha:a];
}

static CGFloat map_log(CGFloat p, CGFloat lo, CGFloat hi) {
   if (p < 0) p = 0; if (p > 1) p = 1;
   return lo * pow(hi / lo, p);
}

static NSString *format_param_value(uint32_t idx, double x, const char *name) {
   (void)name;
   CGFloat p = (CGFloat)x;
   switch (idx) {
      case 0: return [NSString stringWithFormat:@"%.0f%%", p * 150.0];
      case 1: return [NSString stringWithFormat:@"%+.0f ct", (p - 0.5) * 200.0];
      case 2: return [NSString stringWithFormat:@"%+.1f dB/o", (p - 0.5) * 24.0];
      case 3: return [NSString stringWithFormat:@"%.2f×", map_log(p, 0.25, 4.0)];
      case 4: {
         CGFloat sec = map_log(p, 0.05, 6.0);
         return sec < 1.0 ? [NSString stringWithFormat:@"%.0f ms", sec * 1000.0] : [NSString stringWithFormat:@"%.2f s", sec];
      }
      case 5: {
         CGFloat ms = map_log(p, 0.0003, 0.05) * 1000.0;
         return ms < 10.0 ? [NSString stringWithFormat:@"%.1f ms", ms] : [NSString stringWithFormat:@"%.0f ms", ms];
      }
      case 6: return [NSString stringWithFormat:@"%.0f%%", p * 100.0];
      case 7: {
         CGFloat a = map_log(p, 0.15, 0.85);
         if (a > 0.985) a = 0.985;
         CGFloat hz = -log(1.0 - a) * 48000.0 / (2.0 * M_PI);
         return hz < 1000.0 ? [NSString stringWithFormat:@"%.0f Hz", hz] : [NSString stringWithFormat:@"%.1f kHz", hz / 1000.0];
      }
      case 8: return [NSString stringWithFormat:@"%.0f%%", p * 100.0];
      case 9: return [NSString stringWithFormat:@"%.2f×", pow(2.0, (p - 0.5) * 0.8)];
      case 10: {
         CGFloat hz = map_log(p, 150.0, 18000.0);
         return hz < 1000.0 ? [NSString stringWithFormat:@"%.0f Hz", hz] : [NSString stringWithFormat:@"%.1f kHz", hz / 1000.0];
      }
      case 11: return [NSString stringWithFormat:@"%.1f×", 1.0 + p * 6.0];
      case 12: return [NSString stringWithFormat:@"%.0f%%", p * 200.0];
      case 13: return [NSString stringWithFormat:@"%.2f×", map_log(p, 0.35, 2.8)];
      default: return [NSString stringWithFormat:@"%.2f", x];
   }
}

@class MGController;

@interface MGView : NSView {
   MGController *__unsafe_unretained _ctrl;
   double _vals[64];
   int _knobCount;
   int _dragIndex;
   CGFloat _dragStartY;
   double _dragStartVal;
   CGFloat _pulse;
   int _hoverIndex;
}
- (instancetype)initWithController:(MGController *)ctrl;
- (void)refreshValues;
- (void)pulseTest;
- (double)valueAtIndex:(int)i;
- (void)setValue:(double)v atIndex:(int)i;
- (CGFloat)pulseValue;
- (void)decayPulse;
@end

@interface MGController : NSObject <NSWindowDelegate> {
   mg_gui_callbacks _cb;
   MGView *_view;
   NSWindow *_window;
   NSTimer *_timer;
   BOOL _embedded;
   BOOL _visible;
   BOOL _floating;
   NSString *_title;
}
- (instancetype)initWithCallbacks:(const mg_gui_callbacks *)cb;
- (MGView *)view;
- (void)setParentView:(void *)parent;
- (void)setTransientView:(void *)parent;
- (void)suggestTitle:(const char *)title;
- (BOOL)show;
- (BOOL)hide;
- (BOOL)isVisible;
- (BOOL)embedded;
- (void)refresh;
- (void)paramChanged:(uint32_t)idx value:(double)v;
- (void)testStrikeKey:(int)key;
- (const mg_gui_callbacks *)cb;
- (void)poll:(NSTimer *)t;
- (void)startTimer;
- (void)stopTimer;
- (void)shutdown;
@end

@implementation MGView
- (instancetype)initWithController:(MGController *)ctrl {
   self = [super initWithFrame:NSMakeRect(0, 0, kGW, kGH)];
   if (self) {
      _ctrl = ctrl;
      _knobCount = 0;
      _dragIndex = -1;
      _hoverIndex = -1;
      _pulse = 0.0;
   }
   return self;
}
- (BOOL)isOpaque { return YES; }
- (BOOL)acceptsFirstMouse:(NSEvent *)e { (void)e; return YES; }
- (BOOL)acceptsFirstResponder { return YES; }

- (void)refreshValues {
   const mg_gui_callbacks *cb = [_ctrl cb];
   _knobCount = (int)cb->n_params;
   if (_knobCount > 64) _knobCount = 64;
   if (cb->get_params) cb->get_params(cb->ctx, _vals);
}
- (void)pulseTest {
   _pulse = 1.0;
   [self setNeedsDisplay:YES];
}

static void draw_text(NSString *s, CGFloat x, CGFloat top, CGFloat width, NSFont *font,
                      NSColor *color, NSTextAlignment align, CGFloat kern, BOOL shadow) {
   NSMutableParagraphStyle *ps = [[NSMutableParagraphStyle alloc] init];
   ps.alignment = align;
   ps.lineBreakMode = NSLineBreakByTruncatingTail;
   NSMutableDictionary *attrs = [NSMutableDictionary dictionary];
   attrs[NSFontAttributeName] = font;
   attrs[NSForegroundColorAttributeName] = color;
   attrs[NSParagraphStyleAttributeName] = ps;
   if (kern > 0.0) attrs[NSKernAttributeName] = @(kern);
   if (shadow) {
      NSShadow *sh = [[NSShadow alloc] init];
      sh.shadowColor = [NSColor colorWithCalibratedRed:0 green:0 blue:0 alpha:0.75];
      sh.shadowBlurRadius = 8.0;
      sh.shadowOffset = NSMakeSize(0, -2);
      attrs[NSShadowAttributeName] = sh;
   }
   NSAttributedString *as = [[NSAttributedString alloc] initWithString:s attributes:attrs];
   CGFloat w = width > 0.0 ? width : ceil([as size].width) + 2.0;
   CGFloat h = ceil([as size].height) + 2.0;
   [as drawInRect:NSMakeRect(x, kGH - top - h, w, h)];
}

- (void)knobCenter:(int)idx x:(CGFloat *)outX top:(CGFloat *)outTop {
   int col = idx % 3;
   int row = idx / 3;
   CGFloat px = 552.0, pw = 448.0;
   CGFloat colw = (pw - 36.0) / 3.0;
   *outX = px + 18.0 + (col + 0.5) * colw;
   *outTop = 108.0 + row * 88.0;
}

- (void)drawKnob:(int)idx {
   CGFloat cxTop, cyTop;
   [self knobCenter:idx x:&cxTop top:&cyTop];
   CGPoint c = top_pt(cxTop, cyTop);
   CGContextRef ctx = [[NSGraphicsContext currentContext] CGContext];
   CGFloat val = (CGFloat)_vals[idx];
   if (!(val >= 0.0)) val = 0.0; if (val > 1.0) val = 1.0;
   BOOL active = (_dragIndex == idx || _hoverIndex == idx);

   // soft shadow under the knob
   CGContextSaveGState(ctx);
   CGContextSetShadowWithColor(ctx, CGSizeMake(0, -3), 9.0,
      [[NSColor colorWithCalibratedRed:0 green:0 blue:0 alpha:0.55] CGColor]);
   CGContextSetRGBFillColor(ctx, 0.025, 0.020, 0.018, 1.0);
   CGContextAddEllipseInRect(ctx, CGRectMake(c.x - 29.0, c.y - 29.0, 58.0, 58.0));
   CGContextFillPath(ctx);
   CGContextRestoreGState(ctx);

   // radial bronze body
   CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
   CGFloat comps[8] = {
      active ? 0.30 : 0.22, active ? 0.20 : 0.155, active ? 0.105 : 0.09, 1.0,
      0.020, 0.018, 0.020, 1.0
   };
   CGFloat locs[2] = {0.0, 1.0};
   CGGradientRef grad = CGGradientCreateWithColorComponents(cs, comps, locs, 2);
   CGContextSaveGState(ctx);
   CGContextAddEllipseInRect(ctx, CGRectMake(c.x - 27.0, c.y - 27.0, 54.0, 54.0));
   CGContextClip(ctx);
   CGContextDrawRadialGradient(ctx, grad, CGPointMake(c.x - 7.0, c.y + 7.0), 1.0, c, 28.0,
                               kCGGradientDrawsAfterEndLocation);
   CGContextRestoreGState(ctx);
   CGGradientRelease(grad);

   // bezel ring
   CGContextSetLineWidth(ctx, 1.6);
   CGContextSetRGBStrokeColor(ctx, 0.88, 0.66, 0.34, active ? 0.90 : 0.52);
   CGContextAddEllipseInRect(ctx, CGRectMake(c.x - 27.5, c.y - 27.5, 55.0, 55.0));
   CGContextStrokePath(ctx);

   // value track arc
   CGFloat r = 21.0;
   CGFloat startDeg = 225.0;
   CGFloat sweepDeg = 270.0 * val;
   CGContextSetLineCap(ctx, kCGLineCapRound);
   CGContextSetLineWidth(ctx, 3.4);
   CGContextSetRGBStrokeColor(ctx, 0.28, 0.24, 0.20, 0.85);
   CGContextAddArc(ctx, c.x, c.y, r, startDeg * M_PI / 180.0,
                   (startDeg - 270.0) * M_PI / 180.0, 1);
   CGContextStrokePath(ctx);
   if (sweepDeg > 0.4) {
      CGContextSaveGState(ctx);
      CGContextSetShadowWithColor(ctx, CGSizeMake(0, 0), 6.0,
         [[NSColor colorWithCalibratedRed:1.0 green:0.65 blue:0.22 alpha:0.65] CGColor]);
      CGContextSetRGBStrokeColor(ctx, 1.0, 0.78, 0.38, 0.98);
      CGContextAddArc(ctx, c.x, c.y, r, startDeg * M_PI / 180.0,
                      (startDeg - sweepDeg) * M_PI / 180.0, 1);
      CGContextStrokePath(ctx);
      CGContextRestoreGState(ctx);
   }

   // pointer
   CGFloat ang = (startDeg - sweepDeg) * M_PI / 180.0;
   CGFloat ix = c.x + cos(ang) * 8.0, iy = c.y + sin(ang) * 8.0;
   CGFloat ox = c.x + cos(ang) * 18.5, oy = c.y + sin(ang) * 18.5;
   CGContextSetLineCap(ctx, kCGLineCapRound);
   CGContextSetLineWidth(ctx, 2.4);
   CGContextSetRGBStrokeColor(ctx, 1.0, 0.90, 0.68, 0.98);
   CGContextMoveToPoint(ctx, ix, iy);
   CGContextAddLineToPoint(ctx, ox, oy);
   CGContextStrokePath(ctx);
   CGContextSetRGBFillColor(ctx, 1.0, 0.82, 0.45, 0.95);
   CGContextAddEllipseInRect(ctx, CGRectMake(c.x - 2.8, c.y - 2.8, 5.6, 5.6));
   CGContextFillPath(ctx);
   CGColorSpaceRelease(cs);

   const mg_gui_callbacks *cb = [_ctrl cb];
   NSString *name = [NSString stringWithUTF8String:cb->names[idx]];
   NSString *valText = format_param_value((uint32_t)idx, _vals[idx], cb->names[idx]);
   NSFont *nf = [NSFont fontWithName:@"AvenirNext-Medium" size:10.0];
   if (!nf) nf = [NSFont systemFontOfSize:10.0 weight:NSFontWeightMedium];
   NSFont *vf = [NSFont fontWithName:@"AvenirNext-Medium" size:9.2];
   if (!vf) vf = [NSFont systemFontOfSize:9.2 weight:NSFontWeightMedium];
   NSColor *ncol = active ? col255(255, 240, 210, 1.0) : col255(242, 230, 212, 0.94);
   NSColor *vcol = active ? col255(255, 218, 145, 1.0) : col255(238, 196, 128, 0.92);
   draw_text(name, cxTop - 64.0, cyTop + 32.0, 128.0, nf, ncol, NSTextAlignmentCenter, 0.4, NO);
   draw_text(valText, cxTop - 64.0, cyTop + 45.0, 128.0, vf, vcol, NSTextAlignmentCenter, 0.2, NO);
}

- (void)drawTestButton {
   CGContextRef ctx = [[NSGraphicsContext currentContext] CGContext];
   NSRect br = top_rect(606.0, 530.0, 340.0, 48.0);
   NSBezierPath *path = [NSBezierPath bezierPathWithRoundedRect:br xRadius:26.0 yRadius:26.0];
   CGContextSaveGState(ctx);
   CGFloat glow = 0.45 + 0.35 * _pulse;
   CGContextSetShadowWithColor(ctx, CGSizeMake(0, -2), 14.0 + 10.0 * _pulse,
      [[NSColor colorWithCalibratedRed:1.0 green:0.62 blue:0.22 alpha:glow] CGColor]);
   NSGradient *g = [[NSGradient alloc] initWithColorsAndLocations:
      col255(84, 40, 10, 1.0), 0.0,
      col255(172, 92, 18, 1.0), 0.45,
      col255(222, 132, 32, 1.0), 1.0, nil];
   [g drawInBezierPath:path angle:82.0];
   CGContextRestoreGState(ctx);
   [col255(255, 224, 165, 0.82) setStroke];
   path.lineWidth = 1.4;
   [path stroke];
   NSFont *tf = [NSFont fontWithName:@"AvenirNext-DemiBold" size:13.0];
   if (!tf) tf = [NSFont systemFontOfSize:13.0 weight:NSFontWeightBold];
   draw_text(@"TEST  ·  STRIKE C4", 606.0, 544.0, 340.0, tf,
             col255(34, 18, 6, 1.0), NSTextAlignmentCenter, 2.2, NO);
}

- (void)drawChimesEmblem {
   // A small chime-tube emblem fills the unused 15th grid cell.
   CGFloat cxTop, cyTop;
   [self knobCenter:14 x:&cxTop top:&cyTop];
   CGPoint c = top_pt(cxTop, cyTop);
   CGContextRef ctx = [[NSGraphicsContext currentContext] CGContext];
   CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
   CGFloat hs[3] = {46.0, 38.0, 30.0};
   for (int i = 0; i < 3; i++) {
      CGFloat x = c.x - 17.0 + i * 15.0;
      CGFloat y = c.y - 26.0 + (46.0 - hs[i]) * 0.5;
      CGRect r = CGRectMake(x, y, 7.0, hs[i]);
      CGPathRef path = CGPathCreateWithRoundedRect(r, 3.5, 3.5, NULL);
      CGFloat comps[8] = {0.98, 0.80, 0.42, 1.0, 0.42, 0.24, 0.08, 1.0};
      CGFloat locs[2] = {0.0, 1.0};
      CGGradientRef g = CGGradientCreateWithColorComponents(cs, comps, locs, 2);
      CGContextSaveGState(ctx);
      CGContextAddPath(ctx, path);
      CGContextClip(ctx);
      CGContextDrawLinearGradient(ctx, g, CGPointMake(x, y + hs[i]), CGPointMake(x + 7.0, y), 0);
      CGContextRestoreGState(ctx);
      CGGradientRelease(g);
      CGPathRelease(path);
   }
   // top rail and cords
   CGContextSetRGBStrokeColor(ctx, 1.0, 0.82, 0.48, 0.75);
   CGContextSetLineWidth(ctx, 2.0);
   CGContextMoveToPoint(ctx, c.x - 25.0, c.y + 27.0);
   CGContextAddLineToPoint(ctx, c.x + 25.0, c.y + 27.0);
   CGContextStrokePath(ctx);
   CGColorSpaceRelease(cs);
   NSFont *ef = [NSFont fontWithName:@"AvenirNext-Medium" size:8.5];
   if (!ef) ef = [NSFont systemFontOfSize:8.5 weight:NSFontWeightMedium];
   draw_text(@"FREESTANDING CHIMES", cxTop - 64.0, cyTop + 46.0, 128.0, ef, col255(224, 186, 122, 0.80),
             NSTextAlignmentCenter, 1.6, NO);
}

- (void)drawRect:(NSRect)dirtyRect {
   (void)dirtyRect;
   CGContextRef ctx = [[NSGraphicsContext currentContext] CGContext];
   [[NSGraphicsContext currentContext] setImageInterpolation:NSImageInterpolationHigh];
   // Ray-traced hero background (2x pixels for Retina).
   NSData *data = [NSData dataWithBytesNoCopy:(void *)kHeroPng length:kHeroPngLen freeWhenDone:NO];
   NSImage *hero = [[NSImage alloc] initWithData:data];
   if (hero) {
      [hero drawInRect:self.bounds fromRect:NSZeroRect operation:NSCompositingOperationSourceOver
                 fraction:1.0 respectFlipped:NO hints:@{ NSImageHintInterpolation: @(NSImageInterpolationHigh) }];
   } else {
      [[NSColor colorWithCalibratedRed:0.02 green:0.025 blue:0.035 alpha:1.0] setFill];
      NSRectFill(self.bounds);
   }

   // subtle top/bottom vignette for text
   NSGradient *topSh = [[NSGradient alloc] initWithStartingColor:col255(0, 0, 0, 0.42) endingColor:col255(0, 0, 0, 0.0)];
   [topSh drawInRect:top_rect(0, 0, 560, 150) angle:-90.0];
   NSGradient *botSh = [[NSGradient alloc] initWithStartingColor:col255(0, 0, 0, 0.0) endingColor:col255(0, 0, 0, 0.50)];
   [botSh drawInRect:top_rect(0, 520, 620, 140) angle:-90.0];

   // test pulse: golden ripples from the struck tube near the top rim
   if (_pulse > 0.01) {
      CGPoint gc = top_pt(283.0, 182.0);
      for (int ri = 0; ri < 2; ri++) {
         CGFloat rad = (ri == 0 ? 18.0 : 30.0) + (1.0 - _pulse) * (44.0 + 20.0 * ri);
         CGFloat a = _pulse * (ri == 0 ? 0.60 : 0.34);
         CGContextSaveGState(ctx);
         CGContextSetShadowWithColor(ctx, CGSizeMake(0, 0), 12.0,
            [[NSColor colorWithCalibratedRed:1.0 green:0.66 blue:0.25 alpha:0.55 * _pulse] CGColor]);
         CGContextSetLineWidth(ctx, 2.0);
         CGContextSetRGBStrokeColor(ctx, 1.0, 0.80, 0.44, a);
         CGContextAddEllipseInRect(ctx, CGRectMake(gc.x - rad, gc.y - rad, rad * 2.0, rad * 2.0));
         CGContextStrokePath(ctx);
         CGContextRestoreGState(ctx);
      }
   }

   // Left titles (bottom-left origin coordinates handled by draw_text's top)
   NSFont *title = [NSFont fontWithName:@"AvenirNext-DemiBold" size:27.0];
   if (!title) title = [NSFont systemFontOfSize:27.0 weight:NSFontWeightBold];
   NSFont *sub = [NSFont fontWithName:@"AvenirNext-Medium" size:9.5];
   if (!sub) sub = [NSFont systemFontOfSize:9.5 weight:NSFontWeightMedium];
   draw_text(@"ORCHESTRAL CHIMES", 50.0, 44.0, 470.0, title, col255(255, 224, 160, 0.98),
             NSTextAlignmentLeft, 3.2, YES);
   // gold rule
   CGContextSetRGBStrokeColor(ctx, 1.0, 0.74, 0.34, 0.70);
   CGContextSetLineWidth(ctx, 1.2);
   CGContextMoveToPoint(ctx, 52.0, kGH - 86.0);
   CGContextAddLineToPoint(ctx, 238.0, kGH - 86.0);
   CGContextStrokePath(ctx);
   draw_text(@"TUBULAR BELL SYNTHESIZER", 50.0, 92.0, 430.0, sub, col255(226, 190, 138, 0.86),
             NSTextAlignmentLeft, 3.0, YES);

   // Right control panel
   CGFloat px = 552.0, ptop = 34.0, pw = 448.0, ph = 592.0;
   NSRect panel = top_rect(px, ptop, pw, ph);
   NSBezierPath *pp = [NSBezierPath bezierPathWithRoundedRect:panel xRadius:22.0 yRadius:22.0];
   CGContextSaveGState(ctx);
   CGContextSetShadowWithColor(ctx, CGSizeMake(0, -4), 18.0,
      [[NSColor colorWithCalibratedRed:0 green:0 blue:0 alpha:0.55] CGColor]);
   [col255(18, 19, 25, 0.72) setFill];
   [pp fill];
   CGContextRestoreGState(ctx);
   // panel border + subtle inner highlight
   [col255(255, 206, 132, 0.30) setStroke];
   pp.lineWidth = 1.2;
   [pp stroke];
   NSFont *phfont = [NSFont fontWithName:@"AvenirNext-DemiBold" size:9.5];
   if (!phfont) phfont = [NSFont systemFontOfSize:9.5 weight:NSFontWeightBold];
   draw_text(@"PARAMETERS", px + 20.0, ptop + 16.0, 200.0, phfont, col255(232, 196, 140, 0.78),
             NSTextAlignmentLeft, 2.8, NO);
   draw_text(@"14 CONTROLS", px + pw - 120.0, ptop + 16.0, 100.0, phfont, col255(170, 155, 132, 0.60),
             NSTextAlignmentRight, 1.8, NO);

   // knobs
   NSFont *f0 = [NSFont fontWithName:@"AvenirNext-Medium" size:10.0];
   (void)f0;
   for (int i = 0; i < _knobCount; i++) [self drawKnob:i];
   if (_knobCount <= 14) [self drawChimesEmblem];

   [self drawTestButton];

   NSFont *hint = [NSFont fontWithName:@"AvenirNext-Regular" size:9.5];
   if (!hint) hint = [NSFont systemFontOfSize:9.5];
   draw_text(@"Drag knobs  ·  Click a tube to strike  ·  Double-click resets",
             px + 20.0, ptop + ph - 30.0, pw - 40.0, hint, col255(178, 166, 148, 0.72),
             NSTextAlignmentCenter, 0.1, NO);

   // lower-left caption & hint
   draw_text(@"10 BENDING MODES  ·  SPLIT POLARITIES  ·  8 VOICES", 52.0, 606.0,
             400.0, phfont, col255(204, 170, 120, 0.62), NSTextAlignmentLeft, 1.8, YES);
   NSFont *lhint = [NSFont fontWithName:@"AvenirNext-Regular" size:10.0];
   if (!lhint) lhint = [NSFont systemFontOfSize:10.0];
   draw_text(@"Drag knobs  ·  Click a chime tube to strike its note  ·  Double-click resets",
             52.0, 624.0, 450.0, lhint, col255(220, 208, 190, 0.70), NSTextAlignmentLeft, 0.1, YES);
}

- (int)knobAtTop:(CGFloat)topX topY:(CGFloat)topY {
   for (int i = 0; i < _knobCount; i++) {
      CGFloat cx, ct;
      [self knobCenter:i x:&cx top:&ct];
      CGFloat dx = topX - cx, dy = topY - ct;
      if (dx*dx + dy*dy <= 34.0*34.0) return i;
   }
   return -1;
}
- (BOOL)inTestButton:(CGFloat)topX topY:(CGFloat)topY {
   return topX >= 606.0 && topX <= 946.0 && topY >= 530.0 && topY <= 578.0;
}

- (void)mouseDown:(NSEvent *)event {
   NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
   CGFloat tx = p.x, ty = kGH - p.y;
   _hoverIndex = [self knobAtTop:tx topY:ty];
   int k = _hoverIndex;
   if (k >= 0) {
      if (event.clickCount >= 2) {
         const mg_gui_callbacks *cb = [_ctrl cb];
         double defv = cb->defaults[k];
         [_ctrl paramChanged:(uint32_t)k value:defv];
         _dragIndex = -1;
         [self setNeedsDisplay:YES];
         return;
      }
      _dragIndex = k;
      _dragStartY = p.y;
      _dragStartVal = _vals[k];
      [self setNeedsDisplay:YES];
      return;
   }
   if ([self inTestButton:tx topY:ty]) {
      [_ctrl testStrikeKey:60];
      return;
   }
   // clicking a chime tube strikes the corresponding chromatic note C4..F5
   if (tx >= 112.0 && tx <= 478.0 && ty >= 150.0 && ty <= 470.0) {
      CGFloat u = (tx - 121.0) / (466.0 - 121.0);
      if (u < 0.0) u = 0.0; if (u > 1.0) u = 1.0;
      int k = (int)lround(u * 17.0);
      [_ctrl testStrikeKey:60 + k];
      return;
   }
   _dragIndex = -1;
}
- (void)mouseDragged:(NSEvent *)event {
   if (_dragIndex < 0) return;
   NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
   CGFloat delta = (p.y - _dragStartY) / 145.0;
   double v = _dragStartVal + (double)delta;
   if (v < 0.0) v = 0.0; if (v > 1.0) v = 1.0;
   [_ctrl paramChanged:(uint32_t)_dragIndex value:v];
}
- (void)mouseUp:(NSEvent *)event {
   (void)event;
   _dragIndex = -1;
   [self setNeedsDisplay:YES];
}
- (void)mouseMoved:(NSEvent *)event {
   NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
   int k = [self knobAtTop:p.x topY:kGH - p.y];
   if (k != _hoverIndex) {
      _hoverIndex = k;
      [self setNeedsDisplay:YES];
   }
}
- (double)valueAtIndex:(int)i { return (i >= 0 && i < 64) ? _vals[i] : 0.0; }
- (void)setValue:(double)v atIndex:(int)i { if (i >= 0 && i < 64) _vals[i] = v; }
- (CGFloat)pulseValue { return _pulse; }
- (void)decayPulse { _pulse -= 0.06; if (_pulse < 0.0) _pulse = 0.0; }

@end

@implementation MGController
- (instancetype)initWithCallbacks:(const mg_gui_callbacks *)cb {
   self = [super init];
   if (self) {
      _cb = *cb;
      _title = cb->title ? [NSString stringWithUTF8String:cb->title] : @"Modal Gong";
      _view = [[MGView alloc] initWithController:self];
      _embedded = NO;
      _visible = NO;
      _floating = NO;
      [_view refreshValues];
   }
   return self;
}
- (const mg_gui_callbacks *)cb { return &_cb; }
- (MGView *)view { return _view; }
- (BOOL)embedded { return _embedded; }
- (BOOL)isVisible { return _visible; }

- (void)setParentView:(void *)parent {
   if (!parent) return;
   NSView *pv = (__bridge NSView *)parent;
   _embedded = YES;
   _floating = NO;
   [_view setFrame:NSMakeRect(0, 0, kGW, kGH)];
   [_view setAutoresizingMask:NSViewNotSizable];
   [pv addSubview:_view];
   [_view refreshValues];
}
- (void)setTransientView:(void *)parent {
   if (!parent || !_window) return;
   NSView *pv = (__bridge NSView *)parent;
   NSWindow *pw = [pv window];
   if (pw) [pw addChildWindow:_window ordered:NSWindowAbove];
}
- (void)suggestTitle:(const char *)title {
   if (title && title[0]) {
      _title = [NSString stringWithUTF8String:title];
      if (_window) [_window setTitle:_title];
   }
}
- (void)ensureWindow {
   if (_window) return;
   NSRect frame = NSMakeRect(0, 0, kGW, kGH);
   NSWindowStyleMask style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable;
   _window = [[NSWindow alloc] initWithContentRect:frame styleMask:style
                                            backing:NSBackingStoreBuffered defer:NO];
   [_window setTitle:_title];
   [_window setReleasedWhenClosed:NO];
   [_window setContentView:_view];
   [_window setContentMinSize:NSMakeSize(kGW, kGH)];
   [_window setContentMaxSize:NSMakeSize(kGW, kGH)];
   [_window setDelegate:self];
   [_window setBackgroundColor:[NSColor colorWithCalibratedRed:0.02 green:0.023 blue:0.03 alpha:1.0]];
   [_window center];
}
- (void)startTimer {
   if (_timer) return;
   _timer = [NSTimer scheduledTimerWithTimeInterval:0.05 target:self selector:@selector(poll:) userInfo:nil repeats:YES];
}
- (void)stopTimer {
   if (_timer) {
      [_timer invalidate];
      _timer = nil;
   }
}
- (void)poll:(NSTimer *)t {
   (void)t;
   double old[64];
   int n = (int)_cb.n_params; if (n > 64) n = 64;
   for (int i = 0; i < n; i++) old[i] = [_view valueAtIndex:i];
   [_view refreshValues];
   BOOL changed = NO;
   for (int i = 0; i < n; i++) if (old[i] != [_view valueAtIndex:i]) { changed = YES; break; }
   if ([_view pulseValue] > 0.0) {
      [_view decayPulse];
      changed = YES;
   }
   if (changed) [_view setNeedsDisplay:YES];
}
- (BOOL)show {
   if (_embedded) {
      if (!_view.superview) return NO;
      [_view refreshValues];
      [_view setHidden:NO];
      _visible = YES;
      [self startTimer];
      [_view setNeedsDisplay:YES];
      return YES;
   } else {
      [self ensureWindow];
      [_view refreshValues];
      _visible = YES;
      [self startTimer];
      [NSApp activateIgnoringOtherApps:YES];
      [_window makeKeyAndOrderFront:nil];
      [_view setNeedsDisplay:YES];
      return YES;
   }
}
- (BOOL)hide {
   _visible = NO;
   [self stopTimer];
   if (_embedded) {
      [_view setHidden:YES];
   } else if (_window) {
      [_window orderOut:nil];
   }
   return YES;
}
- (void)refresh {
   [_view refreshValues];
   [_view setNeedsDisplay:YES];
}
- (void)paramChanged:(uint32_t)idx value:(double)v {
   if (idx >= _cb.n_params) return;
   [_view setValue:v atIndex:(int)idx];
   if (_cb.set_param) _cb.set_param(_cb.ctx, idx, v);
   [_view setNeedsDisplay:YES];
}
- (void)testStrikeKey:(int)key {
   if (_cb.test_note) _cb.test_note(_cb.ctx, (int32_t)key, 1.0);
   [_view pulseTest];
   [self startTimer];
}
- (BOOL)windowShouldClose:(NSWindow *)sender {
   (void)sender;
   [self hide];
   if (_cb.closed) _cb.closed(_cb.ctx);
   return NO;
}
- (void)windowWillClose:(NSNotification *)notification {
   (void)notification;
}
- (void)shutdown {
   [self stopTimer];
   _window.delegate = nil;
   [_window orderOut:nil];
   _window = nil;
   [_view removeFromSuperview];
}
- (void)dealloc {
   [self stopTimer];
   _window.delegate = nil;
}
@end

struct mg_gui {
   void *ctrl;
};

mg_gui *mg_gui_create(const mg_gui_callbacks *cb) {
   if (!cb) return NULL;
   mg_gui *g = (mg_gui *)calloc(1, sizeof(mg_gui));
   if (!g) return NULL;
   MGController *c = [[MGController alloc] initWithCallbacks:cb];
   g->ctrl = (__bridge_retained void *)c;
   return g;
}
void mg_gui_destroy(mg_gui *g) {
   if (!g) return;
   if (g->ctrl) {
      MGController *c = (__bridge_transfer MGController *)g->ctrl;
      [c shutdown];
      g->ctrl = NULL;
   }
   free(g);
}
bool mg_gui_set_parent(mg_gui *g, void *parent_nsview) {
   if (!g || !g->ctrl) return false;
   MGController *c = (__bridge MGController *)g->ctrl;
   [c setParentView:parent_nsview];
   return parent_nsview != NULL;
}
bool mg_gui_set_transient(mg_gui *g, void *parent_nsview) {
   if (!g || !g->ctrl) return false;
   MGController *c = (__bridge MGController *)g->ctrl;
   [c setTransientView:parent_nsview];
   return parent_nsview != NULL;
}
void mg_gui_suggest_title(mg_gui *g, const char *title) {
   if (!g || !g->ctrl) return;
   MGController *c = (__bridge MGController *)g->ctrl;
   [c suggestTitle:title];
}
bool mg_gui_show(mg_gui *g) {
   if (!g || !g->ctrl) return false;
   MGController *c = (__bridge MGController *)g->ctrl;
   return [c show];
}
bool mg_gui_hide(mg_gui *g) {
   if (!g || !g->ctrl) return false;
   MGController *c = (__bridge MGController *)g->ctrl;
   return [c hide];
}
bool mg_gui_is_visible(mg_gui *g) {
   if (!g || !g->ctrl) return false;
   MGController *c = (__bridge MGController *)g->ctrl;
   return [c isVisible];
}
bool mg_gui_has_parent(mg_gui *g) {
   if (!g || !g->ctrl) return false;
   MGController *c = (__bridge MGController *)g->ctrl;
   return [c embedded];
}
void mg_gui_get_size(uint32_t *w, uint32_t *h) {
   if (w) *w = MG_GUI_WIDTH;
   if (h) *h = MG_GUI_HEIGHT;
}
