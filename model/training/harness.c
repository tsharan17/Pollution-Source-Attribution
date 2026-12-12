/* Parity harness: runs the REAL polso_app.c + polso_fw.c on recorded rows.
   Input rows: step r_ohm valid t_c rh_pct mq_mv mq_ok newframe cf1x3 cumx6 is_before
   Output per window: t_end, 25 features, 16 trunk outputs, 2 MQ features, 6 size shares */
#include "main.h"
CoreDebug_t host_coredebug; DWT_t host_dwt; uint32_t SystemCoreClock = 170000000u;
uint8_t host_flash[4096]; static USART_t host_usart; UART_HandleTypeDef hcom_uart[1] = {{&host_usart}};
#define printf(...) ((void)0)
#include "../polso_app.c"
#undef printf
int main(int argc, char **argv)
{
  FILE *f = fopen(argv[1], "r"), *o = fopen(argv[2], "w");
  static float row[1000000][20]; int n = 0;
  while (n < 1000000 && fscanf(f, "%f %f %f %f %f %f %f %f %f %f %f %f %f %f %f %f %f %f %f",
         &row[n][0], &row[n][1], &row[n][2], &row[n][3], &row[n][4], &row[n][5], &row[n][6], &row[n][7],
         &row[n][8], &row[n][9], &row[n][10], &row[n][11], &row[n][12], &row[n][13], &row[n][14], &row[n][15],
         &row[n][16], &row[n][17], &row[n][18]) == 19) n++;
  PolSo_App_Init();
  /* baseline: feed the first 200 'before' rows in the board's BASELINE phase (exactly its own code) */
  start_baseline();
  int fed = 0;
  for (int i = 0; i < n && phase == PH_B0; i++)
  {
    /* board: the first 200 heater steps after warm-up are the baseline */
    PolSo_App_SetMQ((uint32_t)row[i][5], (uint8_t)row[i][6]);
    PolSo_App_GasStep((uint8_t)row[i][0], row[i][1], (uint8_t)row[i][2], row[i][3], row[i][4]);
    fed++;
  }
  /* now replay the whole session from row 0 in RUNNING phase */
  uint32_t last_end = 0xFFFFFFFFu;
  for (int i = 0; i < n; i++)
  {
    if (row[i][7] > 0.5f)
    {
      for (int b = 0; b < 3; b++) fw.last_frame.cf1[b] = (uint16_t)row[i][8 + b];
      for (int b = 0; b < 6; b++) fw.last_frame.cum[b] = (uint16_t)row[i][11 + b];
      fw.frame_this_sec = 1;
    }
    PolSo_App_SetMQ((uint32_t)row[i][5], (uint8_t)row[i][6]);
    PolSo_App_GasStep((uint8_t)row[i][0], row[i][1], (uint8_t)row[i][2], row[i][3], row[i][4]);
    if (res.t_end != last_end && res.label != FW_LBL_WARMUP && res.label != FW_LBL_FAULT)
    {
      last_end = res.t_end;
      float emb[16], mqf[2], p6[6];
      trunk_embed(res.feat, emb); mq_features(mqf); window_profile(p6);
      fprintf(o, "%d", i);
      for (int k = 0; k < 25; k++) fprintf(o, " %.7g", res.feat[k]);
      for (int k = 0; k < 16; k++) fprintf(o, " %.7g", emb[k]);
      fprintf(o, " %.7g %.7g", mqf[0], mqf[1]);
      for (int k = 0; k < 6; k++) fprintf(o, " %.7g", p6[k]);
      { float hh[APP_N_IN], z[APP_N_IN], ph[APP_N_CLS], sh[3]; build_head_input(emb, mqf, p6, hh, sh); head_forward(hh, z, ph);
        float dmin = 1e9f; for (int k = 0; k < APP_N_CLS; k++) if (mdl.cn[k]) { float dd = class_dist(z, k); if (dd < dmin) dmin = dd; }
        fprintf(o, " %.7g", mq_v0); for (int k = 0; k < 5; k++) fprintf(o, " %.7g", ph[k]); fprintf(o, " %.7g\n", dmin); }
    }
    else if (res.t_end != last_end) last_end = res.t_end;
  }
  fclose(o);
  fprintf(stderr, "rows %d, baseline rows %d, mq_v0 %.1f\n", n, fed, mq_v0);
  return 0;
}
