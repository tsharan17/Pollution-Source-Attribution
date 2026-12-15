/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include <stdio.h>
#include <string.h>
#include "bme68x_port.h"   /* Bosch BME68x driver + STM32 glue */
#include "polso_app.h"     /* PolSo v1: twin model + on-chip learning */
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* One decoded PMS7003 frame (all values from the sensor datasheet) */
typedef struct
{
  uint16_t pm1_cf1, pm25_cf1, pm10_cf1;   /* ug/m3, "CF=1" (factory/lab) */
  uint16_t pm1_atm, pm25_atm, pm10_atm;   /* ug/m3, "atmospheric" -> use these */
  uint16_t n03, n05, n10, n25, n50, n100; /* particle counts per 0.1 L air:
                                             >0.3, >0.5, >1.0, >2.5, >5.0, >10 um */
} PMS_Data_t;

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
#define PRINT_PERIOD_MS     1000U   /* print sensor values every 1 s          */
#define PMS_TIMEOUT_MS      3000U   /* warn if no valid frame for this long    */
#define PMS_FRAME_LEN       32U     /* PMS7003 frame = 32 bytes                */
#define RX_BUF_SIZE         256U    /* ring buffer for bytes from the ISR      */

/* BME688 register names (BME68X_REG_CHIP_ID = 0xD0, BME68X_CHIP_ID = 0x61,
   BME68X_REG_VARIANT_ID = 0xF0) come from Bosch's bme68x_defs.h */

/* BME688 parallel mode: 10-step heater profile, IDENTICAL to the digital twin
   (params.py HEATER_PROFILE / firmware_c/model_params.h FW_HEATER_PROFILE).
   Parallel mode runs on a ~140 ms base cycle; each step lasts
   BME_STEP_MULT x 140 ms = 980 ms  ->  ~1 step per second, ~9.8 s per scan. */
#define BME_N_STEPS            10U
#define BME_BASE_MS            140U    /* parallel-mode base cycle, ms        */
#define BME_STEP_MULT          7U      /* 7 x 140 ms = 0.98 s per heater step */
#define BME_POLL_MS            100U    /* read new data faster than 140 ms    */

/* MQ gas sensor on PA0 (ADC1_IN1) through a 10k / 15k divider */
#define MQ_VDDA_MV             3300U   /* ADC reference = 3.3 V on the Nucleo */
#define MQ_DIV_TOP_OHM         10000U  /* R1: AO -> PA0                       */
#define MQ_DIV_BOT_OHM         15000U  /* R2: PA0 -> GND                      */
#define MQ_SAMPLES             16U     /* average this many ADC readings      */
#define MQ_WARMUP_MS           180000U /* heater warm-up after power-on: 3 min*/
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

COM_InitTypeDef BspCOMInit;
__IO uint32_t BspButtonState = BUTTON_RELEASED;
ADC_HandleTypeDef hadc1;

I2C_HandleTypeDef hi2c1;

UART_HandleTypeDef huart1;

/* USER CODE BEGIN PV */
static uint32_t last_print_ms = 0;   /* time of last print                   */
static uint32_t button_count  = 0;   /* how many times B1 was pressed        */

/* --- UART receive (interrupt) -> ring buffer --- */
static uint8_t           uart1_rx_byte;              /* 1-byte IT buffer     */
static volatile uint8_t  rx_buf[RX_BUF_SIZE];
static volatile uint16_t rx_head = 0;                /* written by ISR       */
static volatile uint16_t rx_tail = 0;                /* read by main loop    */
static volatile uint32_t uart_errors = 0;            /* overrun/noise/etc.   */

/* --- PMS7003 frame parser state --- */
static uint8_t    pms_frame[PMS_FRAME_LEN];
static uint8_t    pms_idx = 0;
static PMS_Data_t pms;                   /* latest good reading              */
static uint32_t   pms_good = 0;          /* frames with correct checksum     */
static uint32_t   pms_bad  = 0;          /* frames with wrong checksum/length*/
static uint32_t   pms_last_ok_ms = 0;    /* time of last good frame          */

/* --- BME688 (I2C1: SDA = PB7, SCL = PA15) --- */
static uint8_t    bme_addr = 0;          /* 7-bit address found: 0x76 / 0x77 */
static uint8_t    bme_variant = 0xFF;    /* 0x01 = BME688                    */
static struct bme68x_dev         bme;           /* Bosch driver handle    */
static struct bme68x_conf        bme_conf;      /* oversampling / filter  */
static struct bme68x_heatr_conf  bme_heatr;     /* gas hot-plate settings */
static struct bme68x_data        bme_fields[3]; /* parallel mode: <=3 per read */
static uint8_t    bme_ready = 0;         /* 1 = driver initialised           */

/* Heater profile (deg C) and duration multipliers - must match the twin */
static uint16_t   bme_temp_prof[BME_N_STEPS] = {150, 200, 250, 300, 350, 400, 350, 300, 250, 200};
static uint16_t   bme_mul_prof[BME_N_STEPS]  = {BME_STEP_MULT, BME_STEP_MULT, BME_STEP_MULT,
                                                BME_STEP_MULT, BME_STEP_MULT, BME_STEP_MULT,
                                                BME_STEP_MULT, BME_STEP_MULT, BME_STEP_MULT,
                                                BME_STEP_MULT};

/* One heater step as the twin sees it: resistance + step index + T/RH/P */
typedef struct
{
  uint8_t  idx;        /* heater step 0..9 (Bosch gas_index)                 */
  uint8_t  valid;      /* 1 = gas valid AND heater stable                    */
  float    r_ohm;      /* last valid gas resistance seen during this step    */
  float    t_c, rh, p_pa;
} BME_Step_t;

static BME_Step_t bme_cur;               /* step currently being measured    */
static uint8_t    bme_cur_active = 0;
static BME_Step_t bme_last;              /* most recent COMPLETED step       */
static uint8_t    bme_have_step = 0;
static float      bme_scan_r[BME_N_STEPS];   /* last complete scan          */
static uint8_t    bme_scan_ok[BME_N_STEPS];
static uint32_t   bme_scans = 0;         /* completed 10-step scans          */
static uint32_t   bme_steps = 0;         /* completed steps                  */
static uint32_t   bme_steps_bad = 0;     /* steps with no valid reading      */
static uint32_t   bme_read_err = 0;      /* I2C / driver read errors         */
static uint32_t   bme_last_poll_ms = 0;

/* --- MQ sensor (ADC1, PA0 / A0) --- */
static uint8_t    mq_ready = 0;          /* 1 = ADC calibrated & usable      */
static uint16_t   mq_raw = 0;            /* averaged ADC value, 0..4095      */
static uint32_t   mq_pin_mv = 0;         /* voltage at PA0, mV (max ~3000)   */
static uint32_t   mq_ao_mv = 0;          /* MQ module AO voltage, mV (0-5000)*/
static uint32_t   mq_fail = 0;           /* ADC read errors                  */
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_USART1_UART_Init(void);
static void MX_I2C1_Init(void);
static void MX_ADC1_Init(void);
/* USER CODE BEGIN PFP */
static void PMS_ProcessByte(uint8_t b);
static void PMS_PollRxBuffer(void);
static void I2C_Scan(void);
static void BME_CheckID(void);
static uint8_t BME_ReadChipID(uint8_t *chip_id);
static void BME_Setup(void);
static void BME_Poll(void);
static void BME_StepDone(const BME_Step_t *st);
static void fmt1(char *buf, size_t n, float v);
static void MQ_Read(void);
/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* Read a big-endian 16-bit value from the frame */
static uint16_t be16(const uint8_t *p)
{
  return (uint16_t)((p[0] << 8) | p[1]);
}

/* Called for every received byte. Finds "0x42 0x4D", collects 32 bytes,
   checks length + checksum, and decodes the values. */
static void PMS_ProcessByte(uint8_t b)
{
  if (pms_idx == 0)
  {
    if (b == 0x42) { pms_frame[pms_idx++] = b; }
    return;
  }
  if (pms_idx == 1)
  {
    if (b == 0x4D)      { pms_frame[pms_idx++] = b; }
    else if (b == 0x42) { pms_idx = 1; }          /* maybe a new start byte */
    else                { pms_idx = 0; }
    return;
  }

  pms_frame[pms_idx++] = b;
  if (pms_idx < PMS_FRAME_LEN) { return; }

  /* Full 32-byte frame received */
  pms_idx = 0;

  uint16_t frame_len = be16(&pms_frame[2]);       /* should be 28 */
  uint16_t sum = 0;
  for (uint8_t i = 0; i < 30; i++) { sum += pms_frame[i]; }
  uint16_t checksum = be16(&pms_frame[30]);

  if ((frame_len != 28U) || (sum != checksum))
  {
    pms_bad++;
    return;
  }

  pms.pm1_cf1  = be16(&pms_frame[4]);
  pms.pm25_cf1 = be16(&pms_frame[6]);
  pms.pm10_cf1 = be16(&pms_frame[8]);
  pms.pm1_atm  = be16(&pms_frame[10]);
  pms.pm25_atm = be16(&pms_frame[12]);
  pms.pm10_atm = be16(&pms_frame[14]);
  pms.n03      = be16(&pms_frame[16]);
  pms.n05      = be16(&pms_frame[18]);
  pms.n10      = be16(&pms_frame[20]);
  pms.n25      = be16(&pms_frame[22]);
  pms.n50      = be16(&pms_frame[24]);
  pms.n100     = be16(&pms_frame[26]);

  pms_good++;
  pms_last_ok_ms = HAL_GetTick();
}

/* Move all bytes the ISR has stored into the parser */
static void PMS_PollRxBuffer(void)
{
  while (rx_tail != rx_head)
  {
    uint8_t b = rx_buf[rx_tail];
    rx_tail = (uint16_t)((rx_tail + 1U) % RX_BUF_SIZE);
    PMS_ProcessByte(b);
    PolSo_App_PmsByte(b);      /* same bytes into the twin firmware core */
  }
}

/* ---------- BME688 bring-up: I2C scan + chip ID ---------- */

/* Try every I2C address and list the ones that answer */
static void I2C_Scan(void)
{
  uint8_t found = 0;
  printf("I2C1 scan (SDA=PB7, SCL=PA15)...\r\n");
  for (uint8_t a = 0x08; a < 0x78; a++)
  {
    if (HAL_I2C_IsDeviceReady(&hi2c1, (uint16_t)(a << 1), 2, 5) == HAL_OK)
    {
      printf("  device found at 0x%02X\r\n", a);
      found++;
      if ((a == 0x76) || (a == 0x77)) { bme_addr = a; }
    }
  }
  if (found == 0U)
  {
    printf("  NO I2C devices -> check SDA/SCL pins, 3V3, GND\r\n");
  }
}

/* Read the chip-ID register; returns 1 on success */
static uint8_t BME_ReadChipID(uint8_t *chip_id)
{
  if (bme_addr == 0U) { return 0; }
  return (HAL_I2C_Mem_Read(&hi2c1, (uint16_t)(bme_addr << 1), BME68X_REG_CHIP_ID,
                           I2C_MEMADD_SIZE_8BIT, chip_id, 1, 50) == HAL_OK) ? 1U : 0U;
}

/* Identify the sensor once at start-up */
static void BME_CheckID(void)
{
  uint8_t chip_id = 0;

  if (bme_addr == 0U)
  {
    printf("BME688: not found at 0x76/0x77\r\n");
    return;
  }
  if (!BME_ReadChipID(&chip_id))
  {
    printf("BME688: chip-ID read failed\r\n");
    return;
  }
  HAL_I2C_Mem_Read(&hi2c1, (uint16_t)(bme_addr << 1), BME68X_REG_VARIANT_ID,
                   I2C_MEMADD_SIZE_8BIT, &bme_variant, 1, 50);

  printf("BME at 0x%02X: chip_id=0x%02X (%s), variant=0x%02X (%s)\r\n",
         bme_addr, chip_id, (chip_id == BME68X_CHIP_ID) ? "OK" : "WRONG",
         bme_variant, (bme_variant == 0x01) ? "BME688" :
                      (bme_variant == 0x00) ? "BME680" : "unknown");
}

/* ---------- BME688 measurements (Bosch BME68x Sensor API) ---------- */

/* Format a float with 1 decimal WITHOUT %f (newlib-nano printf has no
   float support by default): 27.43 -> "27.4", -3.25 -> "-3.3" */
static void fmt1(char *buf, size_t n, float v)
{
  int32_t x10 = (int32_t)(v * 10.0f + ((v >= 0.0f) ? 0.5f : -0.5f));
  const char *sign = "";
  if (x10 < 0) { sign = "-"; x10 = -x10; }
  snprintf(buf, n, "%s%ld.%ld", sign, (long)(x10 / 10), (long)(x10 % 10));
}

/* Initialise the Bosch driver and start PARALLEL mode with the twin's
   10-step heater profile. The sensor then cycles through the profile by
   itself forever; we only read the results (BME_Poll). */
static void BME_Setup(void)
{
  int8_t rslt;

  if (bme_addr == 0U) { return; }

  rslt = bme68x_port_init(&bme, &hi2c1, bme_addr);
  if (rslt != BME68X_OK)
  {
    printf("BME688: bme68x_init failed (err %d)\r\n", rslt);
    return;
  }

  /* T/RH/P oversampling (Bosch parallel-mode example values) */
  bme_conf.filter  = BME68X_FILTER_OFF;
  bme_conf.odr     = BME68X_ODR_NONE;
  bme_conf.os_hum  = BME68X_OS_16X;
  bme_conf.os_pres = BME68X_OS_1X;
  bme_conf.os_temp = BME68X_OS_2X;
  rslt = bme68x_set_conf(&bme_conf, &bme);
  if (rslt != BME68X_OK)
  {
    printf("BME688: set_conf failed (err %d)\r\n", rslt);
    return;
  }

  /* 10-step heater profile. shared_heatr_dur = base cycle minus the T/RH/P
     measurement time, so one base cycle is exactly BME_BASE_MS. */
  uint32_t meas_us = bme68x_get_meas_dur(BME68X_PARALLEL_MODE, &bme_conf, &bme);
  bme_heatr.enable           = BME68X_ENABLE;
  bme_heatr.heatr_temp_prof  = bme_temp_prof;
  bme_heatr.heatr_dur_prof   = bme_mul_prof;
  bme_heatr.profile_len      = BME_N_STEPS;
  bme_heatr.shared_heatr_dur = (uint16_t)(BME_BASE_MS - (meas_us / 1000U));
  rslt = bme68x_set_heatr_conf(BME68X_PARALLEL_MODE, &bme_heatr, &bme);
  if (rslt != BME68X_OK)
  {
    printf("BME688: set_heatr_conf failed (err %d)\r\n", rslt);
    return;
  }

  rslt = bme68x_set_op_mode(BME68X_PARALLEL_MODE, &bme);
  if (rslt != BME68X_OK)
  {
    printf("BME688: set_op_mode(PARALLEL) failed (err %d)\r\n", rslt);
    return;
  }

  bme_ready = 1;
  printf("BME688: PARALLEL mode, 10-step profile 150-200-250-300-350-400-350-300-250-200 C\r\n");
  printf("BME688: step = %u x %u ms = %u ms (T/RH/P meas %lu us, shared heat %u ms)\r\n",
         (unsigned)BME_STEP_MULT, (unsigned)BME_BASE_MS,
         (unsigned)(BME_STEP_MULT * BME_BASE_MS), (unsigned long)meas_us,
         (unsigned)bme_heatr.shared_heatr_dur);
}

/* Called when a heater step has finished: keep it, and print a full scan
   summary after the last step (index 9). */
static void BME_StepDone(const BME_Step_t *st)
{
  bme_steps++;
  if (!st->valid) { bme_steps_bad++; }

  bme_last = *st;
  bme_have_step = 1;

  /* hand every completed heater step to PolSo (drives the 1 Hz model tick) */
  PolSo_App_GasStep(st->idx, st->r_ohm, st->valid, st->t_c, st->rh);
  bme_scan_r[st->idx]  = st->r_ohm;
  bme_scan_ok[st->idx] = st->valid;

  /* Raw data line for dataset recording (key 'g' toggles it). One line per
     heater step (~1 s). Integers only (no %f): T and RH are x100.
     D,ms,step,heat_C,R_ohm,valid,Tx100,RHx100,P_Pa,
       pm1,pm25,pm10 (atm),pm1,pm25,pm10 (cf1),n03,n05,n10,n25,n50,n100,
       pms_age_ms,pms_good,pms_bad,mq_raw,mq_mV,mq_ok                    */
  if (PolSo_App_ShowLog())
  {
    uint32_t now_ms = HAL_GetTick();
    uint32_t age = (pms_good == 0U) ? 999999UL : (now_ms - pms_last_ok_ms);
    printf("D,%lu,%u,%u,%lu,%u,%ld,%ld,%lu,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%lu,%lu,%lu,%u,%lu,%u\r\n",
           (unsigned long)now_ms, (unsigned)st->idx, (unsigned)bme_temp_prof[st->idx % BME_N_STEPS],
           (unsigned long)(st->r_ohm + 0.5f), (unsigned)st->valid,
           (long)(st->t_c * 100.0f), (long)(st->rh * 100.0f), (unsigned long)(st->p_pa + 0.5f),
           pms.pm1_atm, pms.pm25_atm, pms.pm10_atm, pms.pm1_cf1, pms.pm25_cf1, pms.pm10_cf1,
           pms.n03, pms.n05, pms.n10, pms.n25, pms.n50, pms.n100,
           (unsigned long)age, (unsigned long)pms_good, (unsigned long)pms_bad,
           (unsigned)mq_raw, (unsigned long)mq_ao_mv, (unsigned)mq_ready);
  }

  if ((st->idx == (BME_N_STEPS - 1U)) && PolSo_App_ShowScans())
  {
    uint8_t n_ok = 0;
    bme_scans++;
    printf("SCAN #%lu (kOhm):", (unsigned long)bme_scans);
    for (uint8_t i = 0; i < BME_N_STEPS; i++)
    {
      char g_s[16];
      fmt1(g_s, sizeof(g_s), bme_scan_r[i] / 1000.0f);
      printf(" %u:%s%s", (unsigned)bme_temp_prof[i], g_s, bme_scan_ok[i] ? "" : "?");
      if (bme_scan_ok[i]) { n_ok++; }
      bme_scan_ok[i] = 0;              /* reset for the next scan */
    }
    printf(" | valid %u/10\r\n", (unsigned)n_ok);
  }
}

/* Read whatever new parallel-mode results the sensor has (non-blocking,
   a few ms of I2C). Every ~140 ms a new reading appears; consecutive
   readings with the same gas_index belong to the same heater step. */
static void BME_Poll(void)
{
  uint8_t n_fields = 0;

  if (!bme_ready) { return; }
  if ((HAL_GetTick() - bme_last_poll_ms) < BME_POLL_MS) { return; }
  bme_last_poll_ms = HAL_GetTick();

  int8_t rslt = bme68x_get_data(BME68X_PARALLEL_MODE, bme_fields, &n_fields, &bme);
  if (rslt == BME68X_W_NO_NEW_DATA) { return; }
  if (rslt != BME68X_OK) { bme_read_err++; return; }

  for (uint8_t i = 0; i < n_fields; i++)
  {
    const struct bme68x_data *d = &bme_fields[i];
    if ((d->status & BME68X_NEW_DATA_MSK) == 0U) { continue; }

    uint8_t idx   = d->gas_index;
    uint8_t valid = ((d->status & BME68X_GASM_VALID_MSK) != 0U) &&
                    ((d->status & BME68X_HEAT_STAB_MSK) != 0U);
    if (idx >= BME_N_STEPS) { continue; }

    /* A different step index means the previous step has finished */
    if (bme_cur_active && (idx != bme_cur.idx))
    {
      BME_StepDone(&bme_cur);
      bme_cur_active = 0;
    }
    if (!bme_cur_active)
    {
      memset(&bme_cur, 0, sizeof(bme_cur));
      bme_cur.idx = idx;
      bme_cur_active = 1;
    }

    /* T/RH/P are valid in every reading; gas only once the plate is hot */
    bme_cur.t_c  = d->temperature;
    bme_cur.rh   = d->humidity;
    bme_cur.p_pa = d->pressure;
    if (valid)
    {
      bme_cur.r_ohm = d->gas_resistance;   /* keep the LAST valid value of the step */
      bme_cur.valid = 1;
    }
  }
}

/* ---------- MQ gas sensor (ADC1 channel 1 = PA0 = A0) ---------- */

/* Take MQ_SAMPLES readings, average them, and convert to voltages:
   PA0 voltage   = raw * 3300 mV / 4095
   MQ AO voltage = PA0 voltage * (R1 + R2) / R2   (undo the divider)   */
static void MQ_Read(void)
{
  uint32_t sum = 0;

  if (!mq_ready) { return; }

  for (uint8_t i = 0; i < MQ_SAMPLES; i++)
  {
    if (HAL_ADC_Start(&hadc1) != HAL_OK) { mq_fail++; return; }
    if (HAL_ADC_PollForConversion(&hadc1, 10) != HAL_OK)
    {
      HAL_ADC_Stop(&hadc1);
      mq_fail++;
      return;
    }
    sum += HAL_ADC_GetValue(&hadc1);
    HAL_ADC_Stop(&hadc1);
  }

  mq_raw    = (uint16_t)(sum / MQ_SAMPLES);
  mq_pin_mv = ((uint32_t)mq_raw * MQ_VDDA_MV) / 4095U;
  mq_ao_mv  = (mq_pin_mv * (MQ_DIV_TOP_OHM + MQ_DIV_BOT_OHM)) / MQ_DIV_BOT_OHM;
}

/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{

  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_USART1_UART_Init();
  MX_I2C1_Init();
  MX_ADC1_Init();
  /* USER CODE BEGIN 2 */
  memset(&pms, 0, sizeof(pms));
  /* Start receiving PMS7003 bytes, one byte per interrupt */
  HAL_UART_Receive_IT(&huart1, &uart1_rx_byte, 1);

  /* Calibrate the ADC once (removes its built-in offset error) */
  if (HAL_ADCEx_Calibration_Start(&hadc1, ADC_SINGLE_ENDED) == HAL_OK)
  {
    mq_ready = 1;
  }
  /* USER CODE END 2 */

  /* Initialize led */
  BSP_LED_Init(LED_GREEN);

  /* Initialize USER push-button, will be used to trigger an interrupt each time it's pressed.*/
  BSP_PB_Init(BUTTON_USER, BUTTON_MODE_EXTI);

  /* Initialize COM1 port (115200, 8 bits (7-bit data + 1 stop bit), no parity */
  BspCOMInit.BaudRate   = 115200;
  BspCOMInit.WordLength = COM_WORDLENGTH_8B;
  BspCOMInit.StopBits   = COM_STOPBITS_1;
  BspCOMInit.Parity     = COM_PARITY_NONE;
  BspCOMInit.HwFlowCtl  = COM_HWCONTROL_NONE;
  if (BSP_COM_Init(COM1, &BspCOMInit) != BSP_ERROR_NONE)
  {
    Error_Handler();
  }

  /* USER CODE BEGIN BSP */

  /* -- Sample board code to send message over COM1 port ---- */
  printf("\r\n==============================\r\n");
  printf("Welcome to STM32 world !\r\n");
  printf("PolSo v1: PMS7003 + BME688 (10-step) + MQ + on-chip model\r\n");
  printf("SYSCLK = %lu Hz\r\n", (unsigned long)HAL_RCC_GetSysClockFreq());
  printf("PMS7003 on USART1 (PA10=RX <- sensor TX), 9600 baud\r\n");
  printf("BME688  on I2C1   (PB7=SDA, PA15=SCL), 100 kHz\r\n");
  printf("MQ      on ADC1   (PA0=A0, via 10k/15k divider), %s\r\n",
         mq_ready ? "ADC calibrated" : "ADC CALIBRATION FAILED");
  printf("Note: MQ heater needs ~3 min warm-up; new sensor ~24 h burn-in\r\n");
  printf("Note: first ~30 s after power-up, PM values settle\r\n");
  printf("==============================\r\n");

  /* Find the BME688 on the I2C bus and check its identity */
  I2C_Scan();
  BME_CheckID();
  BME_Setup();
  printf("==============================\r\n");

  /* PolSo v1 model layer (twin model + on-chip learning) */
  PolSo_App_Init();

  /* -- Sample board code to switch on led ---- */
  BSP_LED_On(LED_GREEN);

  /* USER CODE END BSP */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {

    /* -- Sample board code for User push-button in interrupt mode ---- */
    if (BspButtonState == BUTTON_PRESSED)
    {
      /* Update button state */
      BspButtonState = BUTTON_RELEASED;
      /* -- Sample board code to toggle led ---- */
      BSP_LED_Toggle(LED_GREEN);

      /* ..... Perform your action ..... */
      button_count++;
      printf("Button B1 pressed! (count = %lu)\r\n", (unsigned long)button_count);
    }
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */
    /* 1) Feed any received PMS7003 bytes into the frame parser */
    PMS_PollRxBuffer();

    /* 1b) Collect new BME688 parallel-mode readings (every 100 ms) */
    BME_Poll();

    /* 1c) Keyboard commands from PuTTY (teach / test / train ...) */
    PolSo_App_Poll();

    /* 2) Print once per second (non-blocking) */
    uint32_t now = HAL_GetTick();
    if ((now - last_print_ms) >= PRINT_PERIOD_MS)
    {
      last_print_ms = now;

      /* MQ: read the ADC (takes well under 1 ms) and pass it to PolSo */
      MQ_Read();
      PolSo_App_SetMQ(mq_ao_mv, mq_ready);

      /* the raw per-second sensor line is optional (key '1') */
      if (!PolSo_App_ShowSensors()) { continue; }

      /* ---- PMS7003 part of the line ---- */
      if ((pms_good == 0U) || ((now - pms_last_ok_ms) > PMS_TIMEOUT_MS))
      {
        printf("[t=%lus] PMS: NO DATA (good=%lu bad=%lu err=%lu)",
               (unsigned long)(now / 1000U), (unsigned long)pms_good,
               (unsigned long)pms_bad, (unsigned long)uart_errors);
      }
      else
      {
        printf("[t=%lus] PM1=%3u PM2.5=%3u PM10=%3u ug/m3 >0.3um=%5u",
               (unsigned long)(now / 1000U),
               pms.pm1_atm, pms.pm25_atm, pms.pm10_atm, pms.n03);
      }

      /* ---- MQ part of the line ---- */
      if (mq_ready)
      {
        printf(" | MQ raw=%4u AO=%lu.%02luV%s",
               mq_raw,
               (unsigned long)(mq_ao_mv / 1000U),
               (unsigned long)((mq_ao_mv % 1000U) / 10U),
               (now < MQ_WARMUP_MS) ? " (warming)" : "");
      }
      else
      {
        printf(" | MQ: ADC not ready");
      }

      /* ---- BME688 part of the line: latest COMPLETED heater step ---- */
      if (bme_have_step)
      {
        char t_s[12], rh_s[12], p_s[12], g_s[16];
        fmt1(t_s,  sizeof(t_s),  bme_last.t_c);
        fmt1(rh_s, sizeof(rh_s), bme_last.rh);
        fmt1(p_s,  sizeof(p_s),  bme_last.p_pa / 100.0f);
        fmt1(g_s,  sizeof(g_s),  bme_last.r_ohm / 1000.0f);
        printf(" | T=%sC RH=%s%% P=%shPa | step%u %3uC Gas=%sk%s (steps=%lu bad=%lu err=%lu)\r\n",
               t_s, rh_s, p_s, (unsigned)bme_last.idx, (unsigned)bme_temp_prof[bme_last.idx],
               g_s, bme_last.valid ? "" : "?",
               (unsigned long)bme_steps, (unsigned long)bme_steps_bad,
               (unsigned long)bme_read_err);
      }
      else
      {
        printf(" | BME: waiting for first heater step (err=%lu)\r\n",
               (unsigned long)bme_read_err);
      }
    }
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Configure the main internal regulator output voltage
  */
  HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1_BOOST);

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSI;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSI;
  RCC_OscInitStruct.PLL.PLLM = RCC_PLLM_DIV4;
  RCC_OscInitStruct.PLL.PLLN = 85;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = RCC_PLLQ_DIV2;
  RCC_OscInitStruct.PLL.PLLR = RCC_PLLR_DIV2;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV1;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_4) != HAL_OK)
  {
    Error_Handler();
  }
}

/**
  * @brief ADC1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_ADC1_Init(void)
{

  /* USER CODE BEGIN ADC1_Init 0 */

  /* USER CODE END ADC1_Init 0 */

  ADC_MultiModeTypeDef multimode = {0};
  ADC_ChannelConfTypeDef sConfig = {0};

  /* USER CODE BEGIN ADC1_Init 1 */

  /* USER CODE END ADC1_Init 1 */

  /** Common config
  */
  hadc1.Instance = ADC1;
  hadc1.Init.ClockPrescaler = ADC_CLOCK_SYNC_PCLK_DIV4;
  hadc1.Init.Resolution = ADC_RESOLUTION_12B;
  hadc1.Init.DataAlign = ADC_DATAALIGN_RIGHT;
  hadc1.Init.GainCompensation = 0;
  hadc1.Init.ScanConvMode = ADC_SCAN_DISABLE;
  hadc1.Init.EOCSelection = ADC_EOC_SINGLE_CONV;
  hadc1.Init.LowPowerAutoWait = DISABLE;
  hadc1.Init.ContinuousConvMode = DISABLE;
  hadc1.Init.NbrOfConversion = 1;
  hadc1.Init.DiscontinuousConvMode = DISABLE;
  hadc1.Init.ExternalTrigConv = ADC_SOFTWARE_START;
  hadc1.Init.ExternalTrigConvEdge = ADC_EXTERNALTRIGCONVEDGE_NONE;
  hadc1.Init.DMAContinuousRequests = DISABLE;
  hadc1.Init.Overrun = ADC_OVR_DATA_PRESERVED;
  hadc1.Init.OversamplingMode = DISABLE;
  if (HAL_ADC_Init(&hadc1) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure the ADC multi-mode
  */
  multimode.Mode = ADC_MODE_INDEPENDENT;
  if (HAL_ADCEx_MultiModeConfigChannel(&hadc1, &multimode) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure Regular Channel
  */
  sConfig.Channel = ADC_CHANNEL_1;
  sConfig.Rank = ADC_REGULAR_RANK_1;
  sConfig.SamplingTime = ADC_SAMPLETIME_640CYCLES_5;
  sConfig.SingleDiff = ADC_SINGLE_ENDED;
  sConfig.OffsetNumber = ADC_OFFSET_NONE;
  sConfig.Offset = 0;
  if (HAL_ADC_ConfigChannel(&hadc1, &sConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN ADC1_Init 2 */

  /* USER CODE END ADC1_Init 2 */

}

/**
  * @brief I2C1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_I2C1_Init(void)
{

  /* USER CODE BEGIN I2C1_Init 0 */

  /* USER CODE END I2C1_Init 0 */

  /* USER CODE BEGIN I2C1_Init 1 */

  /* USER CODE END I2C1_Init 1 */
  hi2c1.Instance = I2C1;
  hi2c1.Init.Timing = 0x40B285C2;
  hi2c1.Init.OwnAddress1 = 0;
  hi2c1.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
  hi2c1.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
  hi2c1.Init.OwnAddress2 = 0;
  hi2c1.Init.OwnAddress2Masks = I2C_OA2_NOMASK;
  hi2c1.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
  hi2c1.Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;
  if (HAL_I2C_Init(&hi2c1) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure Analogue filter
  */
  if (HAL_I2CEx_ConfigAnalogFilter(&hi2c1, I2C_ANALOGFILTER_ENABLE) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure Digital filter
  */
  if (HAL_I2CEx_ConfigDigitalFilter(&hi2c1, 0) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN I2C1_Init 2 */

  /* USER CODE END I2C1_Init 2 */

}

/**
  * @brief USART1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_USART1_UART_Init(void)
{

  /* USER CODE BEGIN USART1_Init 0 */

  /* USER CODE END USART1_Init 0 */

  /* USER CODE BEGIN USART1_Init 1 */

  /* USER CODE END USART1_Init 1 */
  huart1.Instance = USART1;
  huart1.Init.BaudRate = 9600;
  huart1.Init.WordLength = UART_WORDLENGTH_8B;
  huart1.Init.StopBits = UART_STOPBITS_1;
  huart1.Init.Parity = UART_PARITY_NONE;
  huart1.Init.Mode = UART_MODE_TX_RX;
  huart1.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart1.Init.OverSampling = UART_OVERSAMPLING_16;
  huart1.Init.OneBitSampling = UART_ONE_BIT_SAMPLE_DISABLE;
  huart1.Init.ClockPrescaler = UART_PRESCALER_DIV1;
  huart1.AdvancedInit.AdvFeatureInit = UART_ADVFEATURE_NO_INIT;
  if (HAL_UART_Init(&huart1) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_UARTEx_SetTxFifoThreshold(&huart1, UART_TXFIFO_THRESHOLD_1_8) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_UARTEx_SetRxFifoThreshold(&huart1, UART_RXFIFO_THRESHOLD_1_8) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_UARTEx_DisableFifoMode(&huart1) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN USART1_Init 2 */

  /* USER CODE END USART1_Init 2 */

}

/**
  * @brief GPIO Initialization Function
  * @param None
  * @retval None
  */
static void MX_GPIO_Init(void)
{
  /* USER CODE BEGIN MX_GPIO_Init_1 */

  /* USER CODE END MX_GPIO_Init_1 */

  /* GPIO Ports Clock Enable */
  __HAL_RCC_GPIOC_CLK_ENABLE();
  __HAL_RCC_GPIOF_CLK_ENABLE();
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();

  /* USER CODE BEGIN MX_GPIO_Init_2 */

  /* USER CODE END MX_GPIO_Init_2 */
}

/* USER CODE BEGIN 4 */

/* Runs inside the USART1 interrupt every time 1 byte arrives.
   Keep it tiny: store the byte, re-arm reception, return. */
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
  if (huart->Instance == USART1)
  {
    uint16_t next = (uint16_t)((rx_head + 1U) % RX_BUF_SIZE);
    if (next != rx_tail)              /* drop byte if buffer is full */
    {
      rx_buf[rx_head] = uart1_rx_byte;
      rx_head = next;
    }
    HAL_UART_Receive_IT(&huart1, &uart1_rx_byte, 1);
  }
}

/* If a UART error happens (overrun, noise, framing), count it and
   restart reception so the sensor stream never stops. */
void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)
{
  if (huart->Instance == USART1)
  {
    uart_errors++;
    __HAL_UART_CLEAR_FLAG(huart, UART_CLEAR_OREF | UART_CLEAR_NEF |
                                 UART_CLEAR_PEF  | UART_CLEAR_FEF);
    HAL_UART_Receive_IT(&huart1, &uart1_rx_byte, 1);
  }
}

/* USER CODE END 4 */

/**
  * @brief BSP Push Button callback
  * @param Button Specifies the pressed button
  * @retval None
  */
void BSP_PB_Callback(Button_TypeDef Button)
{
  if (Button == BUTTON_USER)
  {
    BspButtonState = BUTTON_PRESSED;
  }
}

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}
#ifdef USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
