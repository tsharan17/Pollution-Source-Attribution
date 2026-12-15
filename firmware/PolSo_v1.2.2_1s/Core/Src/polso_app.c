/**
  ******************************************************************************
  * @file    polso_app.c
  * @brief   PolSo v1 application layer - everything runs on the STM32G474.
  *
  *  Lifecycle (printed on the serial port):
  *    1. WARMING   ~3 min   MQ heater + BME688 hot plate stabilise
  *    2. BASELINE  ~3.3 min learn clean-air baseline b0[10] for every heater
  *                          step + MQ clean-air voltage (keep the air clean!)
  *    3. RUNNING            twin firmware core (polso_fw.c) every second,
  *                          a decision every 1 s (60 s window, v1.2.2)
  *
  *  Model = frozen twin trunk (25 -> 32 -> 16, int8, from model_params.h)
  *        + on-chip HEAD (21 -> 5): 16 trunk outputs + 2 MQ + 3 NMF shares.
  *  The head starts as an exact copy of the twin's last layer (so before any
  *  teaching it gives the twin's answer) and is re-trained ON THE STM32 from
  *  labelled real windows. Training is pulled back toward the twin weights,
  *  so classes you never teach are not forgotten.
  *
  *  Keys (type in PuTTY):
  *    c d s x o   label the air NOW: clean / dust / smoke(biomass) /
  *                exhaust(vehicle) / others (v1.2: slot 3 = others)
  *    u           "unknown test" (a source never taught) - test only
  *    n           no label (stop)
  *    m           switch TEACH <-> TEST mode
  *    t           train the head on the STM32 (and save to flash)
  *    w / l       write to / load from flash      r  reset head to the PC model
  *    b           re-learn the clean-air baseline
  *    1 2 3 4     toggle: sensor lines / SCAN lines / features / twin details
  *    p           status, counts, confusion matrix, timings     h  help
  ******************************************************************************
  */
#include <math.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
#include "main.h"
#include "polso_app.h"
#include "polso_fw.h"     /* twin firmware core; includes model_params.h */
#include "pc_head_params.h" /* head trained on the PC from real recordings (v1.2) */

/* ------------------------------------------------------------------------- */
/* Configuration                                                             */
/* ------------------------------------------------------------------------- */
#define APP_N_CLS          FW_N_CLASSES          /* 5 source classes          */
#define APP_N_EMB          MP_H2                 /* 16 trunk outputs          */
#define APP_N_EXTRA        5                     /* MQ 2 + NMF 3              */
#define APP_N_IN           (APP_N_EMB + APP_N_EXTRA)   /* 21 head inputs      */
#define APP_MAX_WIN        300                   /* stored teaching windows   */
#define APP_MIN_WIN        8                     /* per class, to be "taught" */
#define APP_WARM_S         180U                  /* MQ heater warm-up         */
#define APP_B0_SCANS       20U                   /* clean scans for baseline  */
#define APP_SKIP_AFTER_KEY 60U                   /* s: ignore old air after a */
                                                 /*   label key is pressed    */
/* Measured on OUR unit (step 1): parallel mode heats the BME688's own T/RH
   sensor by ~8 C; the twin assumed 1.5 C. Remove the extra 6.5 C so the
   trunk sees the temperature / humidity it was trained with. */
#define APP_EXTRA_SELF_HEAT_C 6.5f
/* 1 = anything far from every TAUGHT class is "unknown" (honest demo mode:
   untaught classes such as industrial cannot be confirmed).             */
#define APP_NOVELTY_STRICT 1
/* v1.2: confidence needed to name a source (the twin used 0.95, which left
   84 % of real windows UNCERTAIN; 0.40 was chosen on the recorded sessions) */
#define APP_CONF_THR       0.40f
/* Head training */
#define APP_TRAIN_ITERS    1000
#define APP_TRAIN_LR       0.20f
#define APP_TRAIN_L2_TAUGHT   0.001f             /* taught classes: learn freely */
#define APP_TRAIN_L2_UNTAUGHT 0.05f              /* untaught: stay near the twin */

/* Flash slot: last 2 KB of the 512 KB flash (bank 2 page 127 in dual-bank
   mode, inside page 127 in single-bank mode). Firmware is far smaller. */
#ifndef APP_FLASH_ADDR
#define APP_FLASH_ADDR     0x0807F800UL
#endif
#define APP_FLASH_MAGIC    0x504F4C53UL          /* "POLS"                    */
#define APP_FLASH_VERSION  2UL   /* v1.2: older saved heads are ignored */

enum { L_VEH = FW_LBL_VEHICLE, L_BIO = FW_LBL_BIOMASS, L_DUST = FW_LBL_DUST,
       L_IND = FW_LBL_INDUSTRIAL, L_BG = FW_LBL_BACKGROUND };
#define APP_LBL_UNKNOWN   20                     /* our own extra states      */
#define APP_LBL_NONE      255

typedef enum { PH_WARM = 0, PH_B0, PH_RUN } app_phase_t;
typedef enum { MODE_TEACH = 0, MODE_TEST } app_mode_t;

/* Everything that is saved to flash (multiple of 8 bytes) */
typedef struct
{
  uint32_t magic, version;
  float    W[APP_N_CLS][APP_N_IN];   /* head weights, standardised inputs    */
  float    b[APP_N_CLS];
  float    mu[APP_N_IN], sd[APP_N_IN];
  float    cmean[APP_N_CLS][APP_N_IN], cvar[APP_N_CLS][APP_N_IN];
  uint16_t cn[APP_N_CLS];            /* taught windows per class             */
  uint16_t pad16;
  float    tau;                      /* novelty threshold                    */
  float    E[3][6];                  /* NMF end-members: dust/comb/diesel    */
  uint32_t trained;
  uint32_t crc;
} app_model_t;

/* ------------------------------------------------------------------------- */
/* State                                                                     */
/* ------------------------------------------------------------------------- */
static fw_state_t  fw;
static fw_result_t res;
static app_model_t mdl;

static app_phase_t phase = PH_WARM;
static app_mode_t  mode  = MODE_TEACH;
static uint32_t    app_t = 0;            /* app seconds (= heater steps)     */
static uint32_t    phase_t0 = 0;

/* baseline learning */
static double      b0_sum[FW_N_STEPS];
static uint32_t    b0_n[FW_N_STEPS];
static double      mq_sum = 0;
static uint32_t    mq_n = 0;
static float       mq_v0 = 1.0f;         /* clean-air MQ voltage (mV)        */
static float       b0[FW_N_STEPS];

/* latest MQ */
static uint32_t    mq_mv = 0;
static uint8_t     mq_ok = 0;
static float       mq_ring[FW_WINDOW_S]; /* ln(AO / AO_clean) per second     */

/* stored windows for on-chip training */
static float       win_emb[APP_MAX_WIN][APP_N_EMB];
static float       win_mq[APP_MAX_WIN][2];
static float       win_p[APP_MAX_WIN][6];
static uint8_t     win_y[APP_MAX_WIN];
static uint16_t    n_win = 0;

/* teaching / testing */
static uint8_t     cur_label = APP_LBL_NONE;
static uint32_t    label_t = 0;
static uint16_t    conf_mx[6][7];        /* truth(5+unknown) x pred(5+unc+unk)*/

/* decision history (own 10-min dominant source) */
#define APP_HIST_N         600U                  /* 10 min of 1 s decisions   */
#define APP_TEACH_EVERY    30U                   /* teach/test once per 30 s,  */
                                                 /* as in v1.2 (1 s windows overlap) */
static uint8_t     hist[APP_HIST_N];
static uint32_t    win_tick = 0;
static uint32_t    hist_n = 0;
static float       head_prev[APP_N_CLS];
static uint8_t     head_prev_ok = 0;

/* display switches */
static uint8_t     show_sensors = 0, show_scans = 0, show_feat = 0, show_twin = 1;
static uint8_t     show_log = 0;     /* 'g': raw D, data lines for the PC logger */

/* timing (DWT cycle counter) */
static uint32_t    cyc_window = 0, cyc_window_max = 0, cyc_train = 0;

/* default NMF end-members over the 6 differential PMS bins
   (0.3-0.5, 0.5-1, 1-2.5, 2.5-5, 5-10, >10 um), count fractions.
   PLACEHOLDERS until taught: replaced by the mean profile of the taught
   dust / smoke / exhaust windows when you press 't'.                     */
static const float E_DEFAULT[3][6] = {
  {0.55f, 0.25f, 0.12f, 0.05f, 0.02f, 0.01f},     /* dust-like        */
  {0.80f, 0.17f, 0.025f, 0.004f, 0.001f, 0.0f},   /* combustion-like  */
  {0.90f, 0.09f, 0.008f, 0.001f, 0.001f, 0.0f},   /* diesel-like      */
};
static const uint8_t NMF_CLASS[3] = { L_DUST, L_BIO, L_VEH };

/* ------------------------------------------------------------------------- */
/* Small helpers                                                             */
/* ------------------------------------------------------------------------- */
static const char *lbl_name(uint8_t l)
{
  switch (l)
  {
    case L_VEH:            return "VEHICLE";
    case L_BIO:            return "BIOMASS";
    case L_DUST:           return "DUST";
    case L_IND:            return "OTHERS";      /* v1.2: slot 3 = others */
    case L_BG:             return "CLEAN";
    case FW_LBL_UNCERTAIN: return "UNCERTAIN";
    case FW_LBL_FAULT:     return "SENSOR-FAULT";
    case FW_LBL_WARMUP:    return "WARMING";
    case FW_LBL_MIXED:     return "MIXED";
    case APP_LBL_UNKNOWN:  return "UNKNOWN";
    default:               return "-";
  }
}

static const char *key_name(uint8_t l)
{
  switch (l)
  {
    case L_VEH: return "exhaust"; case L_BIO: return "smoke"; case L_DUST: return "dust";
    case L_IND: return "others"; case L_BG: return "clean";
    case APP_LBL_UNKNOWN: return "unknown-test"; default: return "none";
  }
}

/* x.y without %f (newlib-nano printf) */
static void f1(char *buf, int n, float v)
{
  int32_t x = (int32_t)(v * 10.0f + ((v >= 0.0f) ? 0.5f : -0.5f));
  const char *sg = "";
  if (x < 0) { sg = "-"; x = -x; }
  snprintf(buf, (size_t)n, "%s%ld.%ld", sg, (long)(x / 10), (long)(x % 10));
}

static void f3(char *buf, int n, float v)
{
  int32_t x = (int32_t)(v * 1000.0f + ((v >= 0.0f) ? 0.5f : -0.5f));
  const char *sg = "";
  if (x < 0) { sg = "-"; x = -x; }
  snprintf(buf, (size_t)n, "%s%ld.%03ld", sg, (long)(x / 1000), (long)(x % 1000));
}

static int pct(float p) { return (int)(p * 100.0f + 0.5f); }

static float es_hpa(float t) { return 6.112f * expf(17.62f * t / (243.12f + t)); }

static void dwt_init(void)
{
  CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
  DWT->CYCCNT = 0;
  DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}

static uint32_t crc32_fnv(const uint8_t *p, uint32_t n)
{
  uint32_t h = 2166136261UL;
  for (uint32_t i = 0; i < n; i++) { h ^= p[i]; h *= 16777619UL; }
  return h;
}

/* ------------------------------------------------------------------------- */
/* Model: frozen twin trunk -> 16 outputs (identical maths to polso_fw.c)    */
/* ------------------------------------------------------------------------- */
static int8_t requant(int32_t acc, int32_t m, int sh)
{
  if (acc < 0) acc = 0;
  int64_t t = ((int64_t)acc * m + ((int64_t)1 << (sh - 1))) >> sh;
  return (int8_t)(t > 127 ? 127 : t);
}

static void trunk_embed(const float x[FW_N_FEAT], float emb[APP_N_EMB])
{
  int8_t q0[MP_N_IN], q1[MP_H1], q2[MP_H2];
  for (int i = 0; i < MP_N_IN; i++)
  {
    float v = (x[i] - MP_MU[i]) * MP_INV_SD[i] * MP_INV_S0;
    v = (v >= 0.0f) ? floorf(v + 0.5f) : -floorf(-v + 0.5f);
    q0[i] = (int8_t)(v > 127.0f ? 127 : (v < -127.0f ? -127 : v));
  }
  for (int j = 0; j < MP_H1; j++)
  {
    int32_t acc = MP_B1[j];
    for (int i = 0; i < MP_N_IN; i++) acc += (int32_t)MP_W1[j * MP_N_IN + i] * q0[i];
    q1[j] = requant(acc, MP_L1_M, MP_L1_SH);
  }
  for (int j = 0; j < MP_H2; j++)
  {
    int32_t acc = MP_B2[j];
    for (int i = 0; i < MP_H1; i++) acc += (int32_t)MP_W2[j * MP_H1 + i] * q1[i];
    q2[j] = requant(acc, MP_L2_M, MP_L2_SH);
    emb[j] = (float)q2[j];
  }
}

/* Twin last layer in raw input space: logit = W0 . h + b0 */
static float twin_w(int c, int j) { return (j < APP_N_EMB) ? (float)MP_W3[c * MP_H2 + j] * MP_L3_SCALE : 0.0f; }
static float twin_b(int c)        { return (float)MP_B3[c] * MP_L3_SCALE; }

static void __attribute__((unused)) head_reset_to_twin(void)
{
  memset(&mdl, 0, sizeof(mdl));
  mdl.magic = APP_FLASH_MAGIC;
  mdl.version = APP_FLASH_VERSION;
  for (int c = 0; c < APP_N_CLS; c++)
  {
    for (int j = 0; j < APP_N_IN; j++) mdl.W[c][j] = twin_w(c, j);
    mdl.b[c] = twin_b(c);
  }
  for (int j = 0; j < APP_N_IN; j++) { mdl.mu[j] = 0.0f; mdl.sd[j] = 1.0f; }
  memcpy(mdl.E, E_DEFAULT, sizeof(mdl.E));
  mdl.tau = 0.0f;
  mdl.trained = 0;
}

/* v1.2: the head trained on the PC from the real recordings (pc_head_params.h) */
static void head_load_pc(void)
{
  memset(&mdl, 0, sizeof(mdl));
  mdl.magic = APP_FLASH_MAGIC;
  mdl.version = APP_FLASH_VERSION;
  for (int c = 0; c < APP_N_CLS; c++)
  {
    for (int j = 0; j < APP_N_IN; j++)
    {
      mdl.W[c][j]     = PCH_W[c * APP_N_IN + j];
      mdl.cmean[c][j] = PCH_CMEAN[c * APP_N_IN + j];
      mdl.cvar[c][j]  = PCH_CVAR[c * APP_N_IN + j];
    }
    mdl.b[c] = PCH_B[c];
    mdl.cn[c] = PCH_CN[c];
  }
  for (int j = 0; j < APP_N_IN; j++) { mdl.mu[j] = PCH_MU[j]; mdl.sd[j] = PCH_SD[j]; }
  for (int k = 0; k < 3; k++) for (int b = 0; b < 6; b++) mdl.E[k][b] = PCH_E[k * 6 + b];
  mdl.tau = PCH_TAU;
  mdl.trained = 1;
}

static void softmax(float *z, int n)
{
  float mx = z[0], s = 0;
  for (int i = 1; i < n; i++) if (z[i] > mx) mx = z[i];
  for (int i = 0; i < n; i++) { z[i] = expf(z[i] - mx); s += z[i]; }
  for (int i = 0; i < n; i++) z[i] /= s;
}

static void head_forward(const float h[APP_N_IN], float z[APP_N_IN], float p[APP_N_CLS])
{
  for (int j = 0; j < APP_N_IN; j++) z[j] = (h[j] - mdl.mu[j]) / mdl.sd[j];
  for (int c = 0; c < APP_N_CLS; c++)
  {
    float a = mdl.b[c];
    for (int j = 0; j < APP_N_IN; j++) a += mdl.W[c][j] * z[j];
    p[c] = a;
  }
  softmax(p, APP_N_CLS);
}

/* Novelty: RMS standardised distance of z to class c */
static float class_dist(const float z[APP_N_IN], int c)
{
  float s = 0;
  for (int j = 0; j < APP_N_IN; j++)
  {
    float d = z[j] - mdl.cmean[c][j];
    s += d * d / (mdl.cvar[c][j] + 0.05f);
  }
  return sqrtf(s / APP_N_IN);
}

/* ------------------------------------------------------------------------- */
/* Extra features: MQ (2) + NMF source shares (3)                            */
/* ------------------------------------------------------------------------- */
/* Window size profile: mean differential counts over valid seconds, as
   fractions - the same quantity polso_fw.c uses for features f0..f5. */
static int window_profile(float p[6])
{
  float d[6] = {0};
  int n = 0;
  for (int k = 0; k < FW_WINDOW_S; k++)
  {
    if (!fw.pm_ok[k]) continue;
    const float *c = fw.cum[k];
    for (int b = 0; b < 5; b++) { float v = c[b] - c[b + 1]; d[b] += (v > 0) ? v : 0; }
    d[5] += c[5];
    n++;
  }
  float tot = 0;
  for (int b = 0; b < 6; b++) tot += d[b];
  if (n == 0 || tot <= 0) { for (int b = 0; b < 6; b++) p[b] = 0; return 0; }
  for (int b = 0; b < 6; b++) p[b] = d[b] / tot;
  return 1;
}

/* Non-negative unmixing of p into the 3 end-members (projected gradient).
   Each bin is re-weighted by 1/mean end-member value so the large-particle
   bins are not drowned by the (always dominant) 0.3-0.5 um count. */
static void nmf_shares(const float p[6], float sh[3])
{
  float w[6], A[3][6], y[6], a[3] = {1.0f / 3, 1.0f / 3, 1.0f / 3};
  for (int b = 0; b < 6; b++)
  {
    float m = (mdl.E[0][b] + mdl.E[1][b] + mdl.E[2][b]) / 3.0f;
    w[b] = 1.0f / (m + 1e-3f);
    y[b] = p[b] * w[b];
    for (int k = 0; k < 3; k++) A[k][b] = mdl.E[k][b] * w[b];
  }
  float L = 0;                                      /* step size bound   */
  for (int k = 0; k < 3; k++) for (int b = 0; b < 6; b++) L += A[k][b] * A[k][b];
  float step = (L > 0) ? 1.0f / L : 0.0f;
  for (int it = 0; it < 80; it++)
  {
    float r[6];
    for (int b = 0; b < 6; b++) r[b] = A[0][b] * a[0] + A[1][b] * a[1] + A[2][b] * a[2] - y[b];
    for (int k = 0; k < 3; k++)
    {
      float g = 0;
      for (int b = 0; b < 6; b++) g += A[k][b] * r[b];
      a[k] -= step * g;
      if (a[k] < 0) a[k] = 0;
    }
  }
  float s = a[0] + a[1] + a[2];
  for (int k = 0; k < 3; k++) sh[k] = (s > 0) ? a[k] / s : 1.0f / 3;
}

/* MQ: mean and slope (per minute) of ln(AO/AO_clean) over the window */
static void mq_features(float mqf[2])
{
  float m = 0, tm = 0;
  int n = FW_WINDOW_S;
  for (int k = 0; k < n; k++) { m += mq_ring[k]; tm += (float)k; }
  m /= n; tm /= n;
  float sxy = 0, sxx = 0;
  uint32_t oldest = app_t + 1U;                    /* slot after newest = oldest */
  for (int k = 0; k < n; k++)
  {
    float y = mq_ring[(oldest + (uint32_t)k) % FW_WINDOW_S];
    float dx = (float)k - tm;
    sxx += dx * dx; sxy += dx * (y - m);
  }
  mqf[0] = m;
  mqf[1] = (sxx > 0) ? (sxy / sxx) * 60.0f : 0.0f;
}

static void build_head_input(const float emb[APP_N_EMB], const float mqf[2],
                             const float p[6], float h[APP_N_IN], float sh_out[3])
{
  float sh[3];
  nmf_shares(p, sh);
  for (int j = 0; j < APP_N_EMB; j++) h[j] = emb[j];
  h[APP_N_EMB + 0] = mqf[0];
  h[APP_N_EMB + 1] = mqf[1];
  h[APP_N_EMB + 2] = sh[0];
  h[APP_N_EMB + 3] = sh[1];
  h[APP_N_EMB + 4] = sh[2];
  if (sh_out) memcpy(sh_out, sh, sizeof(sh));
}

/* ------------------------------------------------------------------------- */
/* Flash storage                                                             */
/* ------------------------------------------------------------------------- */
static int flash_save(void)
{
  FLASH_EraseInitTypeDef er;
  uint32_t page_err = 0;
  mdl.magic = APP_FLASH_MAGIC;
  mdl.version = APP_FLASH_VERSION;
  mdl.crc = crc32_fnv((const uint8_t *)&mdl, (uint32_t)offsetof(app_model_t, crc));

  HAL_FLASH_Unlock();
  __HAL_FLASH_CLEAR_FLAG(FLASH_FLAG_ALL_ERRORS);
  memset(&er, 0, sizeof(er));
  er.TypeErase = FLASH_TYPEERASE_PAGES;
#if defined(FLASH_OPTR_DBANK)
  er.Banks = READ_BIT(FLASH->OPTR, FLASH_OPTR_DBANK) ? FLASH_BANK_2 : FLASH_BANK_1;
#else
  er.Banks = FLASH_BANK_1;
#endif
  er.Page = 127;
  er.NbPages = 1;
  if (HAL_FLASHEx_Erase(&er, &page_err) != HAL_OK) { HAL_FLASH_Lock(); return 0; }

  const uint8_t *src = (const uint8_t *)&mdl;
  for (uint32_t off = 0; off < sizeof(mdl); off += 8U)
  {
    uint64_t dw;
    memcpy(&dw, src + off, 8);
    if (HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD, APP_FLASH_ADDR + off, dw) != HAL_OK)
    {
      HAL_FLASH_Lock();
      return 0;
    }
  }
  HAL_FLASH_Lock();
  return memcmp((const void *)(uintptr_t)APP_FLASH_ADDR, &mdl, sizeof(mdl)) == 0;
}

static int flash_load(void)
{
  app_model_t tmp;
  memcpy(&tmp, (const void *)(uintptr_t)APP_FLASH_ADDR, sizeof(tmp));
  if (tmp.magic != APP_FLASH_MAGIC || tmp.version != APP_FLASH_VERSION) return 0;
  if (tmp.crc != crc32_fnv((const uint8_t *)&tmp, (uint32_t)offsetof(app_model_t, crc))) return 0;
  mdl = tmp;
  return 1;
}

/* ------------------------------------------------------------------------- */
/* On-chip training of the head (multinomial logistic regression, full batch) */
/* ------------------------------------------------------------------------- */
static void train_head(void)
{
  static float Z[APP_MAX_WIN][APP_N_IN];             /* standardised inputs */
  float W0z[APP_N_CLS][APP_N_IN], b0z[APP_N_CLS];
  float cw[APP_N_CLS];
  uint16_t cnt[APP_N_CLS] = {0};
  int n_cls = 0;
  uint32_t t0 = DWT->CYCCNT;

  for (int i = 0; i < n_win; i++) if (win_y[i] < APP_N_CLS) cnt[win_y[i]]++;
  for (int c = 0; c < APP_N_CLS; c++) if (cnt[c] >= APP_MIN_WIN) n_cls++;
  if (n_cls == 0)
  {
    printf(">> TRAIN: need at least %d windows of one class (you have:", APP_MIN_WIN);
    for (int c = 0; c < APP_N_CLS; c++) printf(" %s=%u", key_name((uint8_t)c), cnt[c]);
    printf(")\r\n");
    return;
  }

  /* 1) NMF end-members from taught windows (mean size profile per class) */
  for (int k = 0; k < 3; k++)
  {
    int cls = NMF_CLASS[k];
    if (cnt[cls] < APP_MIN_WIN) continue;
    float m[6] = {0};
    int n = 0;
    for (int i = 0; i < n_win; i++)
      if (win_y[i] == cls) { for (int b = 0; b < 6; b++) m[b] += win_p[i][b]; n++; }
    for (int b = 0; b < 6; b++) mdl.E[k][b] = m[b] / (float)n;
  }

  /* 2) head inputs for every stored window (into Z), their mean / sd,
        then standardise Z in place (saves RAM) */
  for (int i = 0; i < n_win; i++) build_head_input(win_emb[i], win_mq[i], win_p[i], Z[i], NULL);
  for (int j = 0; j < APP_N_IN; j++)
  {
    float m = 0, v = 0;
    for (int i = 0; i < n_win; i++) m += Z[i][j];
    m /= n_win;
    for (int i = 0; i < n_win; i++) { float d = Z[i][j] - m; v += d * d; }
    float sd = sqrtf(v / n_win);
    float floor_sd = (j < APP_N_EMB) ? 2.0f : 0.05f;      /* int8 units / unitless */
    mdl.mu[j] = m;
    mdl.sd[j] = (sd > floor_sd) ? sd : floor_sd;
  }
  for (int i = 0; i < n_win; i++)
    for (int j = 0; j < APP_N_IN; j++) Z[i][j] = (Z[i][j] - mdl.mu[j]) / mdl.sd[j];

  /* 3) prior = the twin's last layer, rewritten for standardised inputs */
  for (int c = 0; c < APP_N_CLS; c++)
  {
    b0z[c] = twin_b(c);
    for (int j = 0; j < APP_N_IN; j++)
    {
      W0z[c][j] = twin_w(c, j) * mdl.sd[j];
      b0z[c] += twin_w(c, j) * mdl.mu[j];
    }
  }
  memcpy(mdl.W, W0z, sizeof(W0z));
  memcpy(mdl.b, b0z, sizeof(b0z));

  /* 4) class weights: balance the taught classes */
  int n_used = 0;
  for (int c = 0; c < APP_N_CLS; c++) n_used += cnt[c];
  for (int c = 0; c < APP_N_CLS; c++)
    cw[c] = cnt[c] ? (float)n_used / ((float)n_cls * (float)cnt[c]) : 0.0f;

  /* 5) gradient descent, L2 pull toward the twin prior */
  for (int it = 0; it < APP_TRAIN_ITERS; it++)
  {
    float gW[APP_N_CLS][APP_N_IN], gb[APP_N_CLS];
    memset(gW, 0, sizeof(gW));
    memset(gb, 0, sizeof(gb));
    float wsum = 0;
    for (int i = 0; i < n_win; i++)
    {
      uint8_t y = win_y[i];
      if (y >= APP_N_CLS || cw[y] == 0.0f) continue;
      float p[APP_N_CLS];
      for (int c = 0; c < APP_N_CLS; c++)
      {
        float a = mdl.b[c];
        for (int j = 0; j < APP_N_IN; j++) a += mdl.W[c][j] * Z[i][j];
        p[c] = a;
      }
      softmax(p, APP_N_CLS);
      for (int c = 0; c < APP_N_CLS; c++)
      {
        float g = cw[y] * (p[c] - ((c == y) ? 1.0f : 0.0f));
        gb[c] += g;
        for (int j = 0; j < APP_N_IN; j++) gW[c][j] += g * Z[i][j];
      }
      wsum += cw[y];
    }
    if (wsum <= 0) break;
    for (int c = 0; c < APP_N_CLS; c++)
    {
      float l2 = (cnt[c] >= APP_MIN_WIN) ? APP_TRAIN_L2_TAUGHT : APP_TRAIN_L2_UNTAUGHT;
      mdl.b[c] -= APP_TRAIN_LR * (gb[c] / wsum);
      for (int j = 0; j < APP_N_IN; j++)
        mdl.W[c][j] -= APP_TRAIN_LR * (gW[c][j] / wsum + l2 * (mdl.W[c][j] - W0z[c][j]));
    }
  }

  /* 6) novelty statistics of every taught class + threshold */
  static float dself[APP_MAX_WIN];
  int nd = 0;
  for (int c = 0; c < APP_N_CLS; c++)
  {
    mdl.cn[c] = (cnt[c] >= APP_MIN_WIN) ? cnt[c] : 0;
    for (int j = 0; j < APP_N_IN; j++) { mdl.cmean[c][j] = 0; mdl.cvar[c][j] = 1.0f; }
    if (!mdl.cn[c]) continue;
    for (int j = 0; j < APP_N_IN; j++)
    {
      float m = 0, v = 0;
      int n = 0;
      for (int i = 0; i < n_win; i++) if (win_y[i] == c) { m += Z[i][j]; n++; }
      m /= n;
      for (int i = 0; i < n_win; i++) if (win_y[i] == c) { float d = Z[i][j] - m; v += d * d; }
      mdl.cmean[c][j] = m;
      mdl.cvar[c][j] = v / n;
    }
  }
  for (int i = 0; i < n_win; i++)
    if (win_y[i] < APP_N_CLS && mdl.cn[win_y[i]]) dself[nd++] = class_dist(Z[i], win_y[i]);
  for (int a = 1; a < nd; a++)                         /* insertion sort    */
  {
    float v = dself[a];
    int b = a - 1;
    while (b >= 0 && dself[b] > v) { dself[b + 1] = dself[b]; b--; }
    dself[b + 1] = v;
  }
  float p95 = nd ? dself[(int)(0.95f * (float)(nd - 1))] : 1.0f;
  mdl.tau = 1.5f * p95;
  if (mdl.tau < 1.5f) mdl.tau = 1.5f;
  mdl.trained = 1;

  /* 7) training-set accuracy */
  int ok = 0, tot = 0;
  for (int i = 0; i < n_win; i++)
  {
    if (win_y[i] >= APP_N_CLS || cw[win_y[i]] == 0.0f) continue;
    float p[APP_N_CLS];
    for (int c = 0; c < APP_N_CLS; c++)
    {
      float a = mdl.b[c];
      for (int j = 0; j < APP_N_IN; j++) a += mdl.W[c][j] * Z[i][j];
      p[c] = a;
    }
    int best = 0;
    for (int c = 1; c < APP_N_CLS; c++) if (p[c] > p[best]) best = c;
    ok += (best == win_y[i]);
    tot++;
  }
  cyc_train = DWT->CYCCNT - t0;

  char tau_s[12];
  f1(tau_s, sizeof(tau_s), mdl.tau);
  printf(">> TRAINED ON STM32: %d windows, %d classes, train accuracy %d/%d, "
         "novelty tau=%s, %lu us\r\n", tot, n_cls, ok, tot, tau_s,
         (unsigned long)(cyc_train / (SystemCoreClock / 1000000U)));
  printf(">> %s\r\n", flash_save() ? "saved to flash" : "FLASH SAVE FAILED");
  head_prev_ok = 0;
}

/* ------------------------------------------------------------------------- */
/* Per-window decision                                                       */
/* ------------------------------------------------------------------------- */
static uint8_t dominant10(uint8_t lab)
{
  hist[hist_n % APP_HIST_N] = lab;
  hist_n++;
  int n = (hist_n < APP_HIST_N) ? (int)hist_n : (int)APP_HIST_N, cnt[APP_N_CLS] = {0}, ans = 0;
  for (int i = 0; i < n; i++) if (hist[i] < APP_N_CLS) { cnt[hist[i]]++; ans++; }
  if (ans < 180) return FW_LBL_UNCERTAIN;  /* same 3 minutes of answers as v1.2 */
  int best = 0;
  for (int c = 1; c < APP_N_CLS; c++) if (cnt[c] > cnt[best]) best = c;
  return (2 * cnt[best] >= ans) ? (uint8_t)best : (uint8_t)FW_LBL_MIXED;
}

static void on_window(void)
{
  uint32_t t0 = DWT->CYCCNT;
  char a[12], b[12], c[12];

  if (res.label == FW_LBL_WARMUP || res.label == FW_LBL_FAULT)
  {
    printf("[t=%lus] %s%s\r\n", (unsigned long)app_t, lbl_name((uint8_t)res.label),
           (res.label == FW_LBL_FAULT) ? " (too few valid PMS frames or gas steps in this minute)" : "");
    head_prev_ok = 0;
    (void)dominant10(APP_LBL_NONE);
    return;
  }

  /* trunk -> embedding, extras -> head input */
  float emb[APP_N_EMB], mqf[2], p6[6], h[APP_N_IN], z[APP_N_IN], ph[APP_N_CLS], sh[3];
  trunk_embed(res.feat, emb);
  mq_features(mqf);
  (void)window_profile(p6);
  build_head_input(emb, mqf, p6, h, sh);
  head_forward(h, z, ph);

  /* smoothing between windows (same as the twin firmware) */
  for (int k = 0; k < APP_N_CLS; k++)
  {
    float raw = ph[k];
    ph[k] = head_prev_ok ? FW_PROB_EMA * head_prev[k] + (1.0f - FW_PROB_EMA) * raw : raw;
    head_prev[k] = ph[k];
  }
  head_prev_ok = 1;
  int best = 0;
  for (int k = 1; k < APP_N_CLS; k++) if (ph[k] > ph[best]) best = k;
  uint8_t lab = (ph[best] >= APP_CONF_THR) ? (uint8_t)best : (uint8_t)FW_LBL_UNCERTAIN;

  /* novelty gate (only once the head has been taught) */
  float dmin = 0.0f;
  if (mdl.trained)
  {
    int any = 0;
    dmin = 1e9f;
    for (int k = 0; k < APP_N_CLS; k++)
      if (mdl.cn[k]) { float d = class_dist(z, k); if (d < dmin) dmin = d; any = 1; }
    if (any)
    {
#if APP_NOVELTY_STRICT
      if (dmin > mdl.tau) lab = APP_LBL_UNKNOWN;
#else
      if (lab < APP_N_CLS && mdl.cn[lab] && class_dist(z, lab) > mdl.tau) lab = APP_LBL_UNKNOWN;
#endif
    }
  }
  uint8_t lab10 = dominant10(lab);
  cyc_window = DWT->CYCCNT - t0;
  if (cyc_window > cyc_window_max) cyc_window_max = cyc_window;

  /* ---- teaching / testing ---- */
  char tag[48] = "";
  /* v1.2.2: 1 s windows overlap by 59 s, so only every 30th one (one per 30 s,
     as in v1.2) is stored for teaching or scored in TEST mode. */
  uint8_t slot = ((win_tick++ % APP_TEACH_EVERY) == 0U);
  uint8_t fresh = slot && (cur_label != APP_LBL_NONE) && (app_t >= label_t + APP_SKIP_AFTER_KEY);
  if (cur_label != APP_LBL_NONE && !fresh && app_t < label_t + APP_SKIP_AFTER_KEY)
  {
    snprintf(tag, sizeof(tag), " | %s: waiting for fresh air", key_name(cur_label));
  }
  else if (fresh && mode == MODE_TEACH && cur_label < APP_N_CLS)
  {
    if (n_win < APP_MAX_WIN)
    {
      memcpy(win_emb[n_win], emb, sizeof(emb));
      memcpy(win_mq[n_win], mqf, sizeof(mqf));
      memcpy(win_p[n_win], p6, sizeof(p6));
      win_y[n_win] = cur_label;
      n_win++;
    }
    uint16_t cnt = 0;
    for (int i = 0; i < n_win; i++) cnt += (win_y[i] == cur_label);
    snprintf(tag, sizeof(tag), " | TEACH %s #%u%s", key_name(cur_label), cnt,
             (n_win >= APP_MAX_WIN) ? " (memory full)" : "");
  }
  else if (fresh && (mode == MODE_TEST || cur_label == APP_LBL_UNKNOWN))
  {
    int tr = (cur_label == APP_LBL_UNKNOWN) ? 5 : cur_label;
    int pr = (lab < APP_N_CLS) ? lab : ((lab == APP_LBL_UNKNOWN) ? 6 : 5);
    if (conf_mx[tr][pr] < 65535U) conf_mx[tr][pr]++;
    uint8_t right = (tr == 5) ? (lab == APP_LBL_UNKNOWN) : (lab == cur_label);
    snprintf(tag, sizeof(tag), " | TEST truth=%s %s", key_name(cur_label), right ? "OK" : "x");
  }

  /* ---- output line ---- */
  f1(a, sizeof(a), res.pm5);
  f1(b, sizeof(b), res.pm5_lo);
  f1(c, sizeof(c), res.pm5_hi);
  if (lab < APP_N_CLS)
    printf("[t=%lus] SOURCE: %s %d%%", (unsigned long)app_t, lbl_name(lab), pct(ph[lab]));
  else
    printf("[t=%lus] SOURCE: %s", (unsigned long)app_t, lbl_name(lab));
  printf(" | shares dust %d%% comb %d%% diesel %d%% | PM2.5 %s (%s-%s) | 10-min: %s",
         pct(sh[0]), pct(sh[1]), pct(sh[2]), a, b, c, lbl_name(lab10));
  if (show_twin)
  {
    int tb = 0;
    for (int k = 1; k < APP_N_CLS; k++) if (res.probs[k] > res.probs[tb]) tb = k;
    char d_s[12];
    f1(d_s, sizeof(d_s), dmin);
    printf(" | twin: %s %d%%%s%s", lbl_name((uint8_t)tb), pct(res.probs[tb]),
           mdl.trained ? " | dist " : "", mdl.trained ? d_s : "");
  }
  printf("%s\r\n", tag);

  if (show_feat)
  {
    printf("   feat:");
    for (int k = 0; k < FW_N_FEAT; k++) { f3(a, sizeof(a), res.feat[k]); printf(" %s", a); }
    f3(a, sizeof(a), mqf[0]); f3(b, sizeof(b), mqf[1]);
    printf(" | mq %s %s\r\n", a, b);
  }
}

/* ------------------------------------------------------------------------- */
/* Public API                                                                */
/* ------------------------------------------------------------------------- */
static void print_help(void)
{
  printf("\r\nPolSo v1.2.2 keys:  c clean  d dust  s smoke  x exhaust  o others  "
         "u unknown-test  n stop\r\n");
  printf("                m teach/test  t train  w save  l load  r reset-to-PC-model  "
         "b relearn baseline\r\n");
  printf("                1 sensors  2 scans  3 features  4 twin  g data-log  p status  h help\r\n\r\n");
}

static void start_baseline(void)
{
  memset(b0_sum, 0, sizeof(b0_sum));
  memset(b0_n, 0, sizeof(b0_n));
  mq_sum = 0;
  mq_n = 0;
  phase = PH_B0;
  phase_t0 = app_t;
  printf(">> learning CLEAN-AIR baseline for %u scans (~%u s) - keep the air clean!\r\n",
         (unsigned)APP_B0_SCANS, (unsigned)(APP_B0_SCANS * 10U));
}

void PolSo_App_Init(void)
{
  dwt_init();
  head_load_pc();
  if (flash_load())
  {
    uint16_t n = 0;
    for (int c = 0; c < APP_N_CLS; c++) n += mdl.cn[c];
    printf(">> loaded head taught on this STM32 from flash (%u windows); 'r' = PC model\r\n", n);
  }
  else
  {
    printf(">> PolSo v1.2.2 (1 s updates) model: trained on %u real windows (CLEAN VEHICLE BIOMASS DUST OTHERS)\r\n",
           (unsigned)PCH_N_WINDOWS);
  }
  printf(">> phase 1/3 WARMING (%u s): MQ heater + BME688 hot plate stabilise\r\n",
         (unsigned)APP_WARM_S);
  print_help();
}

void PolSo_App_PmsByte(uint8_t byte)
{
  if (phase == PH_RUN) fw_uart_rx(&fw, &byte, 1);
}

void PolSo_App_SetMQ(uint32_t ao_mv, uint8_t ok)
{
  mq_mv = ao_mv;
  mq_ok = ok;
}

void PolSo_App_GasStep(uint8_t step, float r_ohm, uint8_t valid, float t_c, float rh_pct)
{
  /* remove the extra self-heating measured on our unit; keep absolute humidity */
  float t_corr = t_c - APP_EXTRA_SELF_HEAT_C;
  float rh_corr = rh_pct * es_hpa(t_c) / es_hpa(t_corr);
  if (rh_corr > 100.0f) rh_corr = 100.0f;
  if (rh_corr < 0.0f) rh_corr = 0.0f;

  app_t++;
  float mq_ln = (mq_ok && mq_mv > 0 && mq_v0 > 0) ? logf((float)mq_mv / mq_v0) : 0.0f;

  if (phase == PH_WARM)
  {
    if (app_t % 10U == 0U)   /* v1.2.1: every 10 s so the dashboard bar moves */
      printf(">> WARMING %lu/%u s\r\n", (unsigned long)app_t, (unsigned)APP_WARM_S);
    if (app_t >= APP_WARM_S) start_baseline();
    return;
  }

  if (phase == PH_B0)
  {
    if (valid && step < FW_N_STEPS && r_ohm >= FW_R_MIN && r_ohm <= FW_R_MAX)
    {
      float ah = 216.7f * (rh_corr / 100.0f * es_hpa(t_corr)) / (273.15f + t_corr);
      float l = logf(r_ohm) + FW_GAMMA_STEP[step] * (ah - FW_AH_REF)
                + FW_AMB_TEMP_COEF * ((t_corr - FW_SELF_HEAT) - 25.0f);
      b0_sum[step] += l;
      b0_n[step]++;
    }
    if (mq_ok && mq_mv > 0) { mq_sum += mq_mv; mq_n++; }

    uint32_t done = app_t - phase_t0;
    if (done % 10U == 0U)   /* v1.2.1: every 10 s */
      printf(">> BASELINE %lu/%u s - keep the air clean\r\n",
             (unsigned long)done, (unsigned)(APP_B0_SCANS * 10U));
    if (done >= APP_B0_SCANS * 10U)
    {
      int ok = 1;
      for (int s = 0; s < FW_N_STEPS; s++)
      {
        if (b0_n[s] < APP_B0_SCANS / 2U) ok = 0;
        b0[s] = b0_n[s] ? (float)(b0_sum[s] / b0_n[s]) : 0.0f;
      }
      if (!ok)
      {
        printf(">> BASELINE: too few valid gas steps - trying again\r\n");
        start_baseline();
        return;
      }
      mq_v0 = mq_n ? (float)(mq_sum / mq_n) : 1.0f;
      fw_init(&fw, b0);
      /* polso_fw.c treats its first FW_WARMUP_S seconds as warm-up; our unit
         is already warm, so skip ahead to the last window of warm-up. */
      fw.sec = FW_WARMUP_S - FW_WINDOW_S;
      memset(mq_ring, 0, sizeof(mq_ring));
      head_prev_ok = 0;
      hist_n = 0;
      win_tick = 0;
      phase = PH_RUN;
      printf(">> baseline learned (MQ clean %lu mV). phase 3/3 RUNNING: "
             "a decision every 1 s (first one after 60 s)\r\n", (unsigned long)(uint32_t)mq_v0);
    }
    return;
  }

  /* PH_RUN: one twin-firmware tick per heater step (~1 s) */
  mq_ring[app_t % FW_WINDOW_S] = mq_ln;
  uint32_t t0 = DWT->CYCCNT;
  int out = fw_tick(&fw, r_ohm, step, valid, t_corr, rh_corr, &res);
  if (out)
  {
    uint32_t cyc_fw = DWT->CYCCNT - t0;
    (void)cyc_fw;
    on_window();
    cyc_window += cyc_fw;          /* report fw + head together */
    if (cyc_window > cyc_window_max) cyc_window_max = cyc_window;
  }
}

static void print_status(void)
{
  uint16_t cnt[APP_N_CLS] = {0};
  for (int i = 0; i < n_win; i++) if (win_y[i] < APP_N_CLS) cnt[win_y[i]]++;
  uint32_t mhz = SystemCoreClock / 1000000U;
  printf("\r\n---- PolSo status ----\r\n");
  printf("phase %s | mode %s | label %s | head %s\r\n",
         phase == PH_RUN ? "RUN" : (phase == PH_B0 ? "BASELINE" : "WARMING"),
         mode == MODE_TEACH ? "TEACH" : "TEST", key_name(cur_label),
         mdl.trained ? "trained (PC or STM32)" : "twin only");
  printf("stored windows %u/%u: clean %u dust %u smoke %u exhaust %u others %u\r\n",
         n_win, APP_MAX_WIN, cnt[L_BG], cnt[L_DUST], cnt[L_BIO], cnt[L_VEH], cnt[L_IND]);  /* last = others */
  printf("timing: last decision %lu us (max %lu us), last training %lu us @ %lu MHz\r\n",
         (unsigned long)(cyc_window / mhz), (unsigned long)(cyc_window_max / mhz),
         (unsigned long)(cyc_train / mhz), (unsigned long)mhz);
  printf("PMS parser frames ok %lu errors %lu\r\n",
         (unsigned long)fw.pms.frames_ok, (unsigned long)fw.pms.errors);
  printf("TEST confusion (rows truth: veh bio dust oth clean unk | cols pred: veh bio dust oth clean unc unk)\r\n");
  for (int r = 0; r < 6; r++)
  {
    printf("  ");
    for (int k = 0; k < 7; k++) printf("%5u", conf_mx[r][k]);
    printf("\r\n");
  }
  printf("----------------------\r\n\r\n");
}

static void handle_key(uint8_t k)
{
  uint8_t newlab = 0xFE;
  switch (k)
  {
    case 'c': newlab = L_BG;   break;
    case 'd': newlab = L_DUST; break;
    case 's': newlab = L_BIO;  break;
    case 'x': newlab = L_VEH;  break;
    case 'o': newlab = L_IND;  break;   /* v1.2: slot 3 = others */
    case 'u': newlab = APP_LBL_UNKNOWN; break;
    case 'n': newlab = APP_LBL_NONE; break;
    case 'm':
      mode = (mode == MODE_TEACH) ? MODE_TEST : MODE_TEACH;
      printf(">> mode: %s\r\n", mode == MODE_TEACH ? "TEACH (labelled windows are stored)"
                                                     : "TEST (labelled windows are scored)");
      return;
    case 't': train_head(); return;
    case 'w': printf(">> %s\r\n", flash_save() ? "saved to flash" : "FLASH SAVE FAILED"); return;
    case 'l': printf(">> %s\r\n", flash_load() ? "loaded from flash" : "nothing valid in flash"); return;
    case 'r': head_load_pc(); head_prev_ok = 0; printf(">> head reset to the PC-trained model (flash unchanged; 'w' to save)\r\n"); return;
    case 'b': if (phase != PH_WARM) start_baseline(); return;
    case '1': show_sensors ^= 1U; printf(">> sensor lines %s\r\n", show_sensors ? "on" : "off"); return;
    case '2': show_scans ^= 1U;   printf(">> SCAN lines %s\r\n", show_scans ? "on" : "off"); return;
    case '3': show_feat ^= 1U;    printf(">> feature dump %s\r\n", show_feat ? "on" : "off"); return;
    case '4': show_twin ^= 1U;    printf(">> twin details %s\r\n", show_twin ? "on" : "off"); return;
    case 'g': show_log ^= 1U;     printf(">> DATA LOG %s\r\n", show_log ? "on" : "off"); return;
    case 'p': print_status(); return;
    case 'h': case '?': print_help(); return;
    default: return;
  }
  cur_label = newlab;
  label_t = app_t;
  if (newlab == APP_LBL_NONE)
    printf(">> label cleared\r\n");
  else
    printf(">> label = %s (%s). First %u s are skipped while the old air clears.\r\n",
           key_name(newlab), mode == MODE_TEACH ? "TEACH" : "TEST", (unsigned)APP_SKIP_AFTER_KEY);
}

void PolSo_App_Poll(void)
{
  UART_HandleTypeDef *u = &hcom_uart[COM1];
  if (__HAL_UART_GET_FLAG(u, UART_FLAG_ORE)) { __HAL_UART_CLEAR_OREFLAG(u); }
  if (__HAL_UART_GET_FLAG(u, UART_FLAG_RXNE))
  {
    uint8_t k = (uint8_t)(u->Instance->RDR & 0xFFU);
    handle_key(k);
  }
}

uint8_t PolSo_App_ShowSensors(void) { return show_sensors; }
uint8_t PolSo_App_ShowScans(void)   { return show_scans; }
uint8_t PolSo_App_ShowLog(void)     { return show_log; }
