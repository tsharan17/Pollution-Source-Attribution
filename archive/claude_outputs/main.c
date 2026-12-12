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
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

COM_InitTypeDef BspCOMInit;
__IO uint32_t BspButtonState = BUTTON_RELEASED;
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
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_USART1_UART_Init(void);
/* USER CODE BEGIN PFP */
static void PMS_ProcessByte(uint8_t b);
static void PMS_PollRxBuffer(void);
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
  }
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
  /* USER CODE BEGIN 2 */
  memset(&pms, 0, sizeof(pms));
  /* Start receiving PMS7003 bytes, one byte per interrupt */
  HAL_UART_Receive_IT(&huart1, &uart1_rx_byte, 1);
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
  printf("PolSo bring-up: NUCLEO-G474RE + PMS7003\r\n");
  printf("SYSCLK = %lu Hz\r\n", (unsigned long)HAL_RCC_GetSysClockFreq());
  printf("PMS7003 on USART1 (PA10=RX <- sensor TX), 9600 baud\r\n");
  printf("Note: first ~30 s after power-up, PM values settle\r\n");
  printf("==============================\r\n");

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

    /* 2) Print once per second (non-blocking) */
    uint32_t now = HAL_GetTick();
    if ((now - last_print_ms) >= PRINT_PERIOD_MS)
    {
      last_print_ms = now;

      if ((pms_good == 0U) || ((now - pms_last_ok_ms) > PMS_TIMEOUT_MS))
      {
        printf("[t=%lus] PMS7003: NO DATA  (good=%lu bad=%lu uart_err=%lu) "
               "-> check TX->D2 wire, 5V, fan running\r\n",
               (unsigned long)(now / 1000U), (unsigned long)pms_good,
               (unsigned long)pms_bad, (unsigned long)uart_errors);
      }
      else
      {
        printf("[t=%lus] PM1.0=%3u  PM2.5=%3u  PM10=%3u ug/m3 | "
               ">0.3um=%5u >2.5um=%4u /0.1L | good=%lu bad=%lu\r\n",
               (unsigned long)(now / 1000U),
               pms.pm1_atm, pms.pm25_atm, pms.pm10_atm,
               pms.n03, pms.n25,
               (unsigned long)pms_good, (unsigned long)pms_bad);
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
