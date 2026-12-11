/**
  ******************************************************************************
  * @file    polso_app.h
  * @brief   PolSo v1 application layer (runs entirely on the STM32G474).
  *
  *  Sensors -> [polso_fw.c: twin firmware core, 25 features, frozen int8 trunk]
  *          -> [this file : clean-air baseline learning, MQ + NMF features,
  *                          on-chip trained head, novelty ("unknown") gate,
  *                          teach / test modes, flash storage, demo output]
  *
  *  The digital-twin model (model_params.h) is built in. The STM32 then
  *  adapts it to the real sensors by itself - no PC computation at runtime.
  ******************************************************************************
  */
#ifndef POLSO_APP_H
#define POLSO_APP_H

#include <stdint.h>

/* Call once after the sensors are initialised */
void    PolSo_App_Init(void);

/* Every byte received from the PMS7003 (from the main-loop ring buffer) */
void    PolSo_App_PmsByte(uint8_t b);

/* Every completed BME688 heater step (~once per 0.98 s) */
void    PolSo_App_GasStep(uint8_t step, float r_ohm, uint8_t valid,
                          float t_c, float rh_pct);

/* Latest MQ module output voltage in mV (call once per second) */
void    PolSo_App_SetMQ(uint32_t ao_mv, uint8_t mq_ok);

/* Call every pass of the main loop: reads keyboard keys, runs commands */
void    PolSo_App_Poll(void);

/* Display switches used by main.c */
uint8_t PolSo_App_ShowSensors(void);   /* per-second raw sensor line */
uint8_t PolSo_App_ShowScans(void);     /* BME688 SCAN lines          */
uint8_t PolSo_App_ShowLog(void);       /* raw "D," data lines (key g) */

#endif /* POLSO_APP_H */
